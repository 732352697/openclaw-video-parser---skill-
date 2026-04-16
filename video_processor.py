"""
视频处理模块
- 音频提取:   下载视频流 → 提取为 temp.mp3
- 关键帧抽取: FFmpeg 场景切换检测 → 关键帧 PNG 序列
- 所有临时文件通过 tempfile 管理，完成后自动清理
"""

from __future__ import annotations

import logging
import shutil
import tempfile
import time
from pathlib import Path
from typing import Callable

import ffmpeg  # pip install ffmpeg-python
import httpx

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# 内部工具
# ─────────────────────────────────────────────────────────────────────────────

def _download_to_temp(
    url: str,
    suffix: str = ".mp4",
    progress_cb: Callable[[int, int], None] | None = None,
    timeout: float = 120.0,
    max_retries: int = 5,
    extra_headers: dict[str, str] | None = None,
) -> Path:
    """
    将远程 URL 流式下载到临时文件，返回其 Path。

    支持断点续传：网络中断时自动从已下载位置重试。

    .. warning::
        调用方负责删除该文件（或通过 TempDir 上下文管理器统一清理）。

    :param url:         媒体直链（支持带 Range 响应的 CDN）
    :param suffix:      临时文件后缀
    :param progress_cb: 可选进度回调 (downloaded_bytes, total_bytes)
    :param timeout:     连接超时秒数（数据传输无超时限制）
    :param max_retries: 最大重试次数（默认 5）
    :param extra_headers: 额外请求头（如 B 站的 Referer/Origin）
    :returns:           已下载的临时文件 Path
    :raises RuntimeError: HTTP 非 200 或重试耗尽
    """
    tmp = Path(tempfile.mktemp(suffix=suffix))
    logger.debug("[Download] %s → %s", url[:80], tmp)

    headers_base = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0 Safari/537.36"
        ),
    }
    if extra_headers:
        headers_base.update(extra_headers)

    retry_count = 0
    downloaded = 0
    total = 0

    while retry_count <= max_retries:
        try:
            # 检查已下载部分（续传）
            if tmp.exists():
                downloaded = tmp.stat().st_size
                logger.debug("[Download] 续传从 %d 字节开始 (重试 %d/%d)", downloaded, retry_count, max_retries)

            headers = dict(headers_base)
            if downloaded > 0:
                headers["Range"] = f"bytes={downloaded}-"

            with httpx.stream(
                "GET",
                url,
                timeout=httpx.Timeout(connect=timeout, read=None, write=None, pool=None),
                follow_redirects=True,
                headers=headers,
            ) as resp:
                # 206 Partial Content 或 200 OK
                if resp.status_code not in (200, 206):
                    raise httpx.HTTPStatusError(
                        f"HTTP {resp.status_code}", request=resp.request, response=resp
                    )

                # 获取总大小
                if resp.status_code == 206:
                    content_range = resp.headers.get("content-range", "")
                    # Content-Range: bytes 51674752-72619021/72619022
                    if "/" in content_range:
                        total = int(content_range.split("/")[-1])
                else:
                    total = int(resp.headers.get("content-length", 0))
                    downloaded = 0  # 200 表示从头开始

                mode = "ab" if resp.status_code == 206 else "wb"
                with open(tmp, mode) as fh:
                    for chunk in resp.iter_bytes(chunk_size=1 << 16):  # 64 KB
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if progress_cb:
                            progress_cb(downloaded, total)

                # 成功下载完整文件
                if total > 0 and downloaded >= total:
                    logger.debug("[Download] 完成, %.1f MB", tmp.stat().st_size / 1e6)
                    return tmp
                elif total == 0:
                    # 未知大小，假设完成
                    logger.debug("[Download] 完成（未知大小）, %.1f MB", tmp.stat().st_size / 1e6)
                    return tmp

        except httpx.HTTPStatusError as exc:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(
                f"[Download] HTTP {exc.response.status_code}: {url[:80]}"
            ) from exc
        except Exception as exc:
            retry_count += 1
            if retry_count > max_retries:
                tmp.unlink(missing_ok=True)
                raise RuntimeError(
                    f"[Download] 下载失败（重试 {max_retries} 次后放弃）: {exc}"
                ) from exc
            logger.warning(
                "[Download] 网络中断: %s, 重试 %d/%d...", exc, retry_count, max_retries
            )
            time.sleep(2 ** retry_count)  # 指数退避: 2, 4, 8, 16, 32 秒

    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"[Download] 下载未完成且重试耗尽: {downloaded}/{total} bytes")


def _run_ffmpeg(stream) -> None:
    """执行 ffmpeg-python 流，出错时附带 stderr 信息。"""
    try:
        stream.run(capture_stdout=True, capture_stderr=True, overwrite_output=True)
    except ffmpeg.Error as exc:
        stderr = exc.stderr.decode("utf-8", errors="replace") if exc.stderr else ""
        raise RuntimeError(f"[FFmpeg] 执行失败:\n{stderr}") from exc


# ─────────────────────────────────────────────────────────────────────────────
# 音频提取
# ─────────────────────────────────────────────────────────────────────────────

def extract_audio(
    video_url: str,
    *,
    audio_url: str | None = None,
    output_dir: Path | None = None,
    audio_bitrate: str = "192k",
    extra_headers: dict[str, str] | None = None,
) -> Path:
    """
    从视频流（或单独音频流）中提取 MP3 文件。

    策略：
    1. 若提供了独立 audio_url → 直接下载纯音轨再编码为 MP3（速度更快）
    2. 否则下载 video_url，用 FFmpeg 抽取音轨

    :param video_url:    视频直链（yt-dlp 返回的 video_url）
    :param audio_url:    可选，独立音轨直链（优先使用）
    :param output_dir:   MP3 输出目录；为 None 时写入系统临时目录
    :param audio_bitrate: MP3 比特率，默认 192k
    :param extra_headers: 下载时附加的 HTTP 请求头（如 B 站 Referer）
    :returns:            输出的 temp.mp3 Path（绝对路径）
    :raises RuntimeError: 下载或转码失败
    """
    out_dir = output_dir or Path(tempfile.gettempdir())
    out_dir.mkdir(parents=True, exist_ok=True)
    audio_out = out_dir / "temp.mp3"

    src_url = audio_url if audio_url else video_url
    logger.info("[Audio] 正在下载源文件...")
    src_file = _download_to_temp(src_url, suffix=".source", extra_headers=extra_headers)

    logger.info("[Audio] FFmpeg 提取音频 → %s", audio_out)
    try:
        _run_ffmpeg(
            ffmpeg
            .input(str(src_file))
            .output(
                str(audio_out),
                format="mp3",
                audio_bitrate=audio_bitrate,
                vn=None,        # 禁用视频流
                ac=2,           # 立体声
                ar=44100,       # 采样率
            )
        )
    finally:
        src_file.unlink(missing_ok=True)
        logger.debug("[Audio] 删除临时源文件 %s", src_file)

    logger.info("[Audio] 完成: %s (%.1f MB)", audio_out, audio_out.stat().st_size / 1e6)
    return audio_out


# ─────────────────────────────────────────────────────────────────────────────
# 关键帧抽取（场景切换检测）
# ─────────────────────────────────────────────────────────────────────────────

def extract_keyframes(
    video_url: str,
    *,
    scene_threshold: float = 0.3,
    output_dir: Path | None = None,
    max_frames: int = 100,
    frame_quality: int = 2,         # ffmpeg -q:v，1-31，越小越好
    extra_headers: dict[str, str] | None = None,
) -> tuple[Path, list[Path]]:
    """
    使用 FFmpeg 场景切换检测抽取关键帧，保存为 PNG 图片序列。

    FFmpeg 过滤器：``select='gt(scene,threshold)'``
    每当相邻帧之间的场景差异度超过阈值时，该帧被保留。

    :param video_url:        视频直链
    :param scene_threshold:  场景切换阈值（0.0-1.0），越大抽帧越少
    :param output_dir:       帧图片输出目录；为 None 时自动创建临时目录
    :param max_frames:       最多保留帧数（防止长视频内存爆炸）
    :param frame_quality:    PNG 压缩质量（ffmpeg -q:v），1 最佳
    :param extra_headers:    下载时附加的 HTTP 请求头（如 B 站 Referer）
    :returns:                (帧目录 Path, 帧图片 Path 列表)，按时间排序
    :raises RuntimeError:    下载或抽帧失败
    """
    if not 0.0 < scene_threshold < 1.0:
        raise ValueError(f"scene_threshold 必须在 (0, 1) 之间，当前: {scene_threshold}")

    # 准备输出目录
    if output_dir is None:
        frames_dir = Path(tempfile.mkdtemp(prefix="keyframes_"))
    else:
        frames_dir = output_dir
        frames_dir.mkdir(parents=True, exist_ok=True)

    logger.info("[Keyframe] 正在下载视频...")
    src_file = _download_to_temp(video_url, suffix=".video", extra_headers=extra_headers)

    frame_pattern = str(frames_dir / "frame_%06d.png")
    logger.info(
        "[Keyframe] FFmpeg 场景检测(threshold=%.2f) → %s",
        scene_threshold,
        frames_dir,
    )

    try:
        _run_ffmpeg(
            ffmpeg
            .input(str(src_file))
            .output(
                frame_pattern,
                vf=f"select='gt(scene,{scene_threshold})',scale=1280:-1",
                vsync="vfr",            # 可变帧率输出（只输出选中的帧）
                **{"q:v": frame_quality},
                format="image2",
            )
        )
    finally:
        src_file.unlink(missing_ok=True)
        logger.debug("[Keyframe] 删除临时视频文件 %s", src_file)

    # 收集并排序输出帧
    frames = sorted(frames_dir.glob("frame_*.png"))
    logger.info("[Keyframe] 检测到 %d 帧", len(frames))

    # 超出上限时均匀采样
    if len(frames) > max_frames:
        step = len(frames) / max_frames
        kept = [frames[int(i * step)] for i in range(max_frames)]
        # 删除未被保留的帧
        kept_set = set(kept)
        for f in frames:
            if f not in kept_set:
                f.unlink(missing_ok=True)
        frames = kept
        logger.info("[Keyframe] 均匀采样后保留 %d 帧", len(frames))

    return frames_dir, frames


# ─────────────────────────────────────────────────────────────────────────────
# 临时目录上下文管理器
# ─────────────────────────────────────────────────────────────────────────────

class TempWorkspace:
    """
    为单次解析任务创建独立的临时工作目录，退出后自动清理。

    用法::

        with TempWorkspace() as ws:
            audio  = extract_audio(video_url, output_dir=ws.path)
            frames_dir, frames = extract_keyframes(video_url, output_dir=ws.frames_path)
            # ... 处理完成后，ws 析构时自动删除所有临时文件

    :param keep_on_error: 发生异常时保留临时目录（用于调试）
    """

    def __init__(self, keep_on_error: bool = False):
        self._keep_on_error = keep_on_error
        self._dir: Path | None = None
        self._error_occurred = False

    @property
    def path(self) -> Path:
        if self._dir is None:
            raise RuntimeError("TempWorkspace 未进入上下文")
        return self._dir

    @property
    def frames_path(self) -> Path:
        """关键帧专用子目录。"""
        p = self.path / "keyframes"
        p.mkdir(exist_ok=True)
        return p

    def __enter__(self) -> "TempWorkspace":
        self._dir = Path(tempfile.mkdtemp(prefix="openclaw_"))
        logger.debug("[TempWorkspace] 创建临时目录: %s", self._dir)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        if exc_type is not None:
            self._error_occurred = True

        if self._dir and self._dir.exists():
            if self._error_occurred and self._keep_on_error:
                logger.warning("[TempWorkspace] 保留临时目录供调试: %s", self._dir)
            else:
                shutil.rmtree(self._dir, ignore_errors=True)
                logger.debug("[TempWorkspace] 已清理临时目录: %s", self._dir)

        return False  # 不吞掉异常
