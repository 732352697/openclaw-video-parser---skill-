"""
主编排器 (Orchestrator)
将 URL Router、MediaFetcher、VideoProcessor 串联成统一流水线。

典型调用::

    from parser import MediaParser

    parser = MediaParser(
        bilibili_cookies="~/cookies_bilibili.txt",
        extract_audio=True,
        extract_frames=True,
    )
    result: ParsedMedia = parser.parse("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    print(result.summary())
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from models import MediaType, ParsedMedia, Platform
from url_router import URLRouter
from media_fetcher import MediaFetcher
from video_processor import TempWorkspace, extract_audio, extract_keyframes

logger = logging.getLogger(__name__)


class MediaParser:
    """
    多平台内容解析器。

    :param youtube_cookies:      YouTube cookies.txt 路径
    :param bilibili_cookies:     B 站 cookies.txt 路径
    :param douyin_apify_token:   抖音 Apify Token
    :param twitter_apify_token:  推特 Apify Token
    :param twitter_rapidapi_key: 推特 RapidAPI Key
    :param extract_audio:        是否提取音频（默认 True）
    :param extract_frames:       是否抽取关键帧（默认 True）
    :param scene_threshold:      场景切换阈值（0-1，默认 0.3）
    :param max_keyframes:        最多保留关键帧数（默认 100）
    :param keep_temp_on_error:   报错时保留临时目录便于调试（默认 False）
    """

    def __init__(
        self,
        youtube_cookies: str | None = None,
        bilibili_cookies: str | None = None,
        douyin_apify_token: str | None = None,
        twitter_apify_token: str | None = None,
        twitter_rapidapi_key: str | None = None,
        extract_audio: bool = True,
        extract_frames: bool = True,
        scene_threshold: float = 0.3,
        max_keyframes: int = 100,
        keep_temp_on_error: bool = False,
        output_dir: str | Path | None = None,
    ):
        self._router = URLRouter()
        self._fetcher = MediaFetcher(
            youtube_cookies=youtube_cookies,
            bilibili_cookies=bilibili_cookies,
            douyin_apify_token=douyin_apify_token,
            twitter_apify_token=twitter_apify_token,
            twitter_rapidapi_key=twitter_rapidapi_key,
        )
        self._do_audio  = extract_audio
        self._do_frames = extract_frames
        self._scene_th  = scene_threshold
        self._max_kf    = max_keyframes
        self._keep_tmp  = keep_temp_on_error

        # 设置输出目录，默认为项目的 output 文件夹
        if output_dir is None:
            self._output_dir = Path(__file__).parent / "output"
        else:
            self._output_dir = Path(output_dir)
        self._output_dir.mkdir(parents=True, exist_ok=True)

    # ── 公开接口 ────────────────────────────────────────────────────────────

    def parse(self, url: str) -> ParsedMedia:
        """
        解析单条 URL，返回 ParsedMedia。

        .. note::
            * 视频平台：下载流 → 提取音频 + 关键帧
            * 公众号：调用 Jina Reader 返回 Markdown
            * 未知平台：仅路由，不做下载

        :param url: 任意支持平台的 URL
        :returns:   ParsedMedia 实例（success=False 时包含 error_message）
        """
        try:
            route = self._router.route(url)
        except ValueError as exc:
            return ParsedMedia(
                url=url,
                platform=Platform.UNKNOWN,
                media_type=MediaType.VIDEO,
                success=False,
                error_message=str(exc),
            )

        logger.info(
            "[Parser] URL=%s  platform=%s  type=%s",
            route.canonical_url,
            route.platform,
            route.media_type,
        )

        if route.media_type == MediaType.ARTICLE:
            return self._parse_article(route.canonical_url, route.platform)
        else:
            return self._parse_video(route.canonical_url, route.platform)

    # ── 私有方法 ────────────────────────────────────────────────────────────

    def _parse_article(self, url: str, platform: Platform) -> ParsedMedia:
        """处理公众号文章。"""
        result = ParsedMedia(url=url, platform=platform, media_type=MediaType.ARTICLE)
        try:
            result.markdown_text = self._fetcher.fetch_article(url)
            logger.info("[Parser] 文章解析成功，文本长度=%d", len(result.markdown_text))
        except Exception as exc:
            result.success = False
            result.error_message = str(exc)
            logger.error("[Parser] 文章解析失败: %s", exc, exc_info=True)
        return result

    def _parse_video(self, url: str, platform: Platform) -> ParsedMedia:
        """处理视频平台：获取元数据 → 提取音频/关键帧。"""
        result = ParsedMedia(url=url, platform=platform, media_type=MediaType.VIDEO)

        # 1. 获取视频元数据
        try:
            meta = self._fetcher.fetch_video_meta(platform, url)
            result.video_meta = meta
            logger.info("[Parser] 元数据获取成功: %s", meta.title)
        except NotImplementedError as exc:
            result.success = False
            result.error_message = str(exc)
            return result
        except Exception as exc:
            result.success = False
            result.error_message = str(exc)
            logger.error("[Parser] 元数据获取失败: %s", exc, exc_info=True)
            return result

        video_url = meta.video_url
        audio_url = meta.audio_url

        if not video_url:
            result.success = False
            result.error_message = "无法获取视频直链，请检查 cookies 或 Token 配置。"
            return result

        # 2. 下载 + 音频/帧处理（共用一个临时工作目录）
        pipeline_start = time.perf_counter()
        with TempWorkspace(keep_on_error=self._keep_tmp) as ws:
            # ── 音频提取 ───────────────────────────────────────────────────
            if self._do_audio:
                t0 = time.perf_counter()
                try:
                    audio_path = extract_audio(
                        video_url,
                        audio_url=audio_url,
                        output_dir=ws.path,
                        extra_headers=meta.http_headers,
                    )
                    # 将音频移到 output 目录，使用视频标题命名
                    import shutil
                    safe_title = "".join(c if c.isalnum() or c in (' ', '-', '_') else '_' for c in meta.title[:50])
                    final_audio = self._output_dir / f"{safe_title}.mp3"
                    # 如果文件已存在，添加时间戳
                    if final_audio.exists():
                        from datetime import datetime
                        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                        final_audio = self._output_dir / f"{safe_title}_{timestamp}.mp3"
                    shutil.copy2(audio_path, final_audio)
                    result.audio_path = final_audio
                    logger.info("[Parser] 音频已保存: %s  耗时: %.1fs", final_audio.absolute(), time.perf_counter() - t0)
                except Exception as exc:
                    logger.warning("[Parser] 音频提取失败（继续）: %s", exc)

            # ── 关键帧抽取 ─────────────────────────────────────────────────
            if self._do_frames:
                t0 = time.perf_counter()
                try:
                    frames_dir, frames = extract_keyframes(
                        video_url,
                        scene_threshold=self._scene_th,
                        output_dir=ws.frames_path,
                        max_frames=self._max_kf,
                        extra_headers=meta.http_headers,
                    )
                    # 将帧目录整体移到 output 目录
                    import shutil
                    safe_title = "".join(c if c.isalnum() or c in (' ', '-', '_') else '_' for c in meta.title[:50])
                    final_frames_dir = self._output_dir / f"{safe_title}_frames"
                    # 如果目录已存在，添加时间戳
                    if final_frames_dir.exists():
                        from datetime import datetime
                        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                        final_frames_dir = self._output_dir / f"{safe_title}_frames_{timestamp}"
                    final_frames_dir.mkdir(parents=True, exist_ok=True)
                    for f in frames:
                        shutil.copy2(f, final_frames_dir / f.name)
                    result.keyframe_dir   = final_frames_dir
                    result.keyframe_paths = sorted(final_frames_dir.glob("*.png"))
                    elapsed = time.perf_counter() - t0
                    logger.info(
                        "[Parser] 关键帧已保存: %d 帧 → %s  耗时: %.1fs (%.1f帧/秒)",
                        len(result.keyframe_paths),
                        final_frames_dir.absolute(),
                        elapsed,
                        len(result.keyframe_paths) / elapsed if elapsed > 0 else 0,
                    )
                except Exception as exc:
                    logger.warning("[Parser] 关键帧抽取失败（继续）: %s", exc)

        # ws.__exit__ 自动清理工作目录
        total_elapsed = time.perf_counter() - pipeline_start
        logger.info(
            "[Parser] ══ 流水线完成 ══  音频=%s  帧数=%d  总耗时: %.1fs",
            "✓" if result.audio_path else "✗",
            len(result.keyframe_paths) if result.keyframe_paths else 0,
            total_elapsed,
        )

        result.success = True
        return result


# ─────────────────────────────────────────────────────────────────────────────
# CLI 入口（方便测试）
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse, sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    ap = argparse.ArgumentParser(description="OpenClaw 媒体解析器")
    ap.add_argument("url",                 help="要解析的 URL")
    ap.add_argument("--no-audio",          action="store_true", help="跳过音频提取")
    ap.add_argument("--no-frames",         action="store_true", help="跳过关键帧抽取")
    ap.add_argument("--scene",             type=float, default=0.3, help="场景切换阈值 (default: 0.3)")
    ap.add_argument("--max-frames",        type=int,   default=100, help="最大关键帧数")
    ap.add_argument("--output-dir",        help="输出目录路径（默认：./output）")
    ap.add_argument("--bilibili-cookies",  help="B站 cookies.txt 路径")
    ap.add_argument("--youtube-cookies",   help="YouTube cookies.txt 路径")
    ap.add_argument("--douyin-token",      help="抖音 Apify Token")
    ap.add_argument("--twitter-token",     help="推特 Apify Token")
    ap.add_argument("--keep-temp",         action="store_true", help="出错时保留临时目录")
    args = ap.parse_args()

    parser = MediaParser(
        youtube_cookies=args.youtube_cookies,
        bilibili_cookies=args.bilibili_cookies,
        douyin_apify_token=args.douyin_token,
        twitter_apify_token=args.twitter_token,
        extract_audio=not args.no_audio,
        extract_frames=not args.no_frames,
        scene_threshold=args.scene,
        max_keyframes=args.max_frames,
        keep_temp_on_error=args.keep_temp,
        output_dir=args.output_dir,
    )

    result = parser.parse(args.url)
    print("\n" + "=" * 60)
    print(result.summary())
    print("=" * 60)

    if not result.success:
        sys.exit(1)
