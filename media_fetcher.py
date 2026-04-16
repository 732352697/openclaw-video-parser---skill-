"""
原始媒体获取模块
- YouTube / B站: yt-dlp 提取视频流 / 音频流 URL
- 微信公众号:    Jina Reader API 转 Markdown
- 抖音 / 推特:   预留第三方 API 接口（Apify 等）
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
import yt_dlp  # pip install yt-dlp

from models import Platform, VideoMeta

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# yt-dlp 公共配置
# ─────────────────────────────────────────────────────────────────────────────

_YTDLP_BASE_OPTS: dict[str, Any] = {
    "quiet": True,
    "no_warnings": True,
    "extract_flat": False,
    # 不下载文件，只获取元信息
    "skip_download": True,
}


def _build_ytdlp_opts(**overrides) -> dict[str, Any]:
    opts = dict(_YTDLP_BASE_OPTS)
    opts.update(overrides)
    return opts


# ─────────────────────────────────────────────────────────────────────────────
# YouTube
# ─────────────────────────────────────────────────────────────────────────────

def fetch_youtube(
    url: str,
    cookies_file: str | None = None,
    max_height: int = 720,
) -> VideoMeta:
    """
    使用 yt-dlp 提取 YouTube 视频直链与音频流。

    :param url:          YouTube 视频 URL
    :param cookies_file: 可选，Netscape cookies.txt 路径（应对年龄限制）
    :param max_height:   视频流最大分辨率高度（默认 720，AI 分析足够用）
    :returns:            VideoMeta，其中 video_url / audio_url 为临时直链
    :raises RuntimeError: 提取失败时抛出
    """
    # 格式策略：720p 以内的最佳视频 + 最佳音频，回退到 720p 合并流
    fmt = (
        f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]"
        f"/bestvideo[height<={max_height}]+bestaudio"
        f"/best[height<={max_height}]"
        f"/best"
    )
    opts = _build_ytdlp_opts(format=fmt)
    if cookies_file:
        opts["cookiefile"] = cookies_file

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info: dict = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise RuntimeError(f"[YouTube] yt-dlp 提取失败: {exc}") from exc

    return _parse_ytdlp_info(info, max_height=max_height)


# ─────────────────────────────────────────────────────────────────────────────
# B 站
# ─────────────────────────────────────────────────────────────────────────────

def fetch_bilibili(
    url: str,
    cookies_file: str | None = None,
    max_height: int = 720,
) -> VideoMeta:
    """
    使用 yt-dlp 提取 B 站视频直链。

    .. note::
        B 站高清流（1080P+）需要登录 Cookie，否则只能拿到 480P 以下。
        将已登录浏览器的 cookies 导出为 Netscape 格式并传入 cookies_file。

    :param url:          B 站 BV/AV 链接
    :param cookies_file: 可选，B 站账号 cookies.txt
    :param max_height:   视频流最大分辨率高度（默认 720）
    :returns:            VideoMeta
    :raises RuntimeError: 提取失败时抛出
    """
    fmt = (
        f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]"
        f"/bestvideo[height<={max_height}]+bestaudio"
        f"/best[height<={max_height}]"
        f"/best"
    )
    opts = _build_ytdlp_opts(
        format=fmt,
        # B 站需要 referer
        http_headers={"Referer": "https://www.bilibili.com"},
    )
    if cookies_file:
        opts["cookiefile"] = cookies_file

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info: dict = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise RuntimeError(f"[Bilibili] yt-dlp 提取失败: {exc}") from exc

    return _parse_ytdlp_info(info, max_height=max_height)


def _parse_ytdlp_info(info: dict, max_height: int = 720) -> VideoMeta:
    """
    将 yt-dlp 的 info_dict 转成 VideoMeta。

    :param max_height: 视频流高度上限，超过此值的纯视频流会被跳过，
                       确保后续下载的是低分辨率流（AI 分析不需要 4K）。
    """
    formats: list[dict] = info.get("formats") or []

    # 找最佳视频流（有视频编码、无音频 → 纯视频流；或直接取 url）
    # reversed() 从高质量到低质量遍历，配合 height 过滤取"不超过 max_height 的最佳流"
    video_url: str | None = None
    video_height: int = 0
    audio_url: str | None = None

    for fmt in reversed(formats):           # yt-dlp 通常从低到高排列
        vcodec = fmt.get("vcodec", "none")
        acodec = fmt.get("acodec", "none")
        furl   = fmt.get("url", "")
        height = fmt.get("height") or 0

        if vcodec != "none" and acodec == "none" and not video_url:
            if height <= max_height:        # ← 关键：跳过超出分辨率上限的流
                video_url = furl
                video_height = height
                logger.info("[Fetcher] 选中视频流: %dp", height)
        if acodec != "none" and vcodec == "none" and not audio_url:
            audio_url = furl

    # 回退：合并流（也尝试限制高度）
    if not video_url:
        # 从 formats 中找高度符合要求的合并流
        for fmt in reversed(formats):
            height = fmt.get("height") or 0
            furl   = fmt.get("url", "")
            if furl and height <= max_height:
                video_url = furl
                video_height = height
                logger.info("[Fetcher] 回退到合并流: %dp", height)
                break
        if not video_url:
            video_url = info.get("url") or (formats[-1].get("url") if formats else None)

    # 检测是否为 B 站视频，添加必要的下载请求头
    http_headers: dict[str, str] = {}
    if video_url and "bilivideo.com" in video_url:
        http_headers = {
            "Referer": "https://www.bilibili.com",
            "Origin": "https://www.bilibili.com",
        }
        logger.debug("[Fetcher] B站视频，添加 Referer/Origin 请求头")

    return VideoMeta(
        title=info.get("title", ""),
        duration=info.get("duration"),
        width=info.get("width"),
        height=info.get("height"),
        fps=info.get("fps"),
        video_url=video_url,
        audio_url=audio_url,
        http_headers=http_headers,
        thumbnail_url=info.get("thumbnail"),
        uploader=info.get("uploader"),
        upload_date=info.get("upload_date"),
        view_count=info.get("view_count"),
        like_count=info.get("like_count"),
        description=info.get("description"),
        raw=info,
    )


# ─────────────────────────────────────────────────────────────────────────────
# 微信公众号 — Jina Reader API
# ─────────────────────────────────────────────────────────────────────────────

JINA_READER_PREFIX = "https://r.jina.ai/"

def fetch_weixin_article(url: str, timeout: float = 30.0) -> str:
    """
    通过 Jina Reader API 将微信公众号文章转换为 Markdown 文本。

    原理：在 URL 前拼接 https://r.jina.ai/ 后请求，Jina 服务器会抓取
    目标页面并返回干净的 Markdown 格式正文。

    :param url:     公众号文章 URL (mp.weixin.qq.com/...)
    :param timeout: HTTP 请求超时秒数
    :returns:       Markdown 格式的文章正文
    :raises RuntimeError: 请求失败或返回非 200 时抛出
    """
    jina_url = JINA_READER_PREFIX + url
    logger.debug("[Weixin] 请求 Jina Reader: %s", jina_url)

    try:
        resp = httpx.get(
            jina_url,
            timeout=timeout,
            follow_redirects=True,
            headers={"Accept": "text/markdown, text/plain, */*"},
        )
        resp.raise_for_status()
    except httpx.TimeoutException as exc:
        raise RuntimeError(f"[Weixin] Jina Reader 请求超时: {exc}") from exc
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(
            f"[Weixin] Jina Reader 返回 HTTP {exc.response.status_code}"
        ) from exc
    except httpx.RequestError as exc:
        raise RuntimeError(f"[Weixin] 网络请求失败: {exc}") from exc

    return resp.text


# ─────────────────────────────────────────────────────────────────────────────
# 抖音 — 预留接口（Apify / 自建 API）
# ─────────────────────────────────────────────────────────────────────────────

def fetch_douyin(
    url: str,
    *,
    apify_token: str | None = None,
    # TODO: 或替换为自建代理 API endpoint
    api_endpoint: str | None = None,
) -> VideoMeta:
    """
    获取抖音视频元数据与直链。

    当前为预留接口，填入 apify_token 后取消注释即可使用 Apify Actor：
    ``apify/tiktok-scraper``

    :param url:          抖音视频 URL（支持短链）
    :param apify_token:  Apify API Token（在 https://console.apify.com/ 获取）
    :param api_endpoint: 自建代理服务 endpoint（二选一）
    :raises NotImplementedError: Token 未配置时抛出
    """
    if not apify_token and not api_endpoint:
        raise NotImplementedError(
            "[Douyin] 请提供 apify_token 或 api_endpoint。\n"
            "Apify Actor 参考: https://apify.com/apify/tiktok-scraper"
        )

    # ── Apify 示例（解除注释后填入实际逻辑）────────────────────────────────
    # import httpx
    # actor_id = "apify~tiktok-scraper"
    # run_url = f"https://api.apify.com/v2/acts/{actor_id}/run-sync-get-dataset-items"
    # payload = {"startUrls": [{"url": url}], "maxItems": 1}
    # resp = httpx.post(
    #     run_url,
    #     json=payload,
    #     headers={"Authorization": f"Bearer {apify_token}"},
    #     timeout=60,
    # )
    # resp.raise_for_status()
    # item = resp.json()[0]
    # return VideoMeta(
    #     title=item.get("text", ""),
    #     video_url=item.get("videoUrl"),
    #     thumbnail_url=item.get("coverUrl"),
    #     uploader=item.get("authorMeta", {}).get("name"),
    #     like_count=item.get("diggCount"),
    #     view_count=item.get("playCount"),
    #     raw=item,
    # )

    raise NotImplementedError("[Douyin] 接口占位，请填入 Token 后启用。")


# ─────────────────────────────────────────────────────────────────────────────
# 推特 / X — 预留接口（Apify / RapidAPI 等）
# ─────────────────────────────────────────────────────────────────────────────

def fetch_twitter(
    url: str,
    *,
    apify_token: str | None = None,
    rapidapi_key: str | None = None,
    api_endpoint: str | None = None,
) -> VideoMeta:
    """
    获取推特视频元数据与直链。

    预留接口，支持以下方式（三选一，填入对应 Token 后取消注释）：
    1. Apify Actor ``apify/twitter-scraper``
    2. RapidAPI ``twitter-video-downloader`` 系列
    3. 自建代理服务

    :raises NotImplementedError: Token 未配置时抛出
    """
    if not apify_token and not rapidapi_key and not api_endpoint:
        raise NotImplementedError(
            "[Twitter] 请提供以下任一凭证: apify_token / rapidapi_key / api_endpoint。"
        )

    # ── Apify 示例（解除注释后填入实际逻辑）────────────────────────────────
    # actor_id = "apify~twitter-scraper"
    # run_url = f"https://api.apify.com/v2/acts/{actor_id}/run-sync-get-dataset-items"
    # payload = {"startUrls": [{"url": url}]}
    # ...

    # ── RapidAPI 示例 ───────────────────────────────────────────────────────
    # resp = httpx.get(
    #     "https://twitter-video-downloader.p.rapidapi.com/api/tweet/",
    #     params={"url": url},
    #     headers={
    #         "X-RapidAPI-Key": rapidapi_key,
    #         "X-RapidAPI-Host": "twitter-video-downloader.p.rapidapi.com",
    #     },
    # )
    # ...

    raise NotImplementedError("[Twitter] 接口占位，请填入 Token 后启用。")


# ─────────────────────────────────────────────────────────────────────────────
# 统一调度入口
# ─────────────────────────────────────────────────────────────────────────────

class MediaFetcher:
    """
    根据平台分发到对应的 fetch_* 函数。

    用法::

        fetcher = MediaFetcher(
            bilibili_cookies="~/cookies_bilibili.txt",
            douyin_apify_token="apify_xxx",
        )
        meta = fetcher.fetch(platform, url)
    """

    def __init__(
        self,
        youtube_cookies: str | None = None,
        bilibili_cookies: str | None = None,
        douyin_apify_token: str | None = None,
        twitter_apify_token: str | None = None,
        twitter_rapidapi_key: str | None = None,
    ):
        self.youtube_cookies      = youtube_cookies
        self.bilibili_cookies     = bilibili_cookies
        self.douyin_apify_token   = douyin_apify_token
        self.twitter_apify_token  = twitter_apify_token
        self.twitter_rapidapi_key = twitter_rapidapi_key

    def fetch_video_meta(self, platform: Platform, url: str) -> VideoMeta:
        """返回视频平台的 VideoMeta（公众号请用 fetch_article）。"""
        if platform == Platform.YOUTUBE:
            return fetch_youtube(url, cookies_file=self.youtube_cookies)
        if platform == Platform.BILIBILI:
            return fetch_bilibili(url, cookies_file=self.bilibili_cookies)
        if platform == Platform.DOUYIN:
            return fetch_douyin(url, apify_token=self.douyin_apify_token)
        if platform == Platform.TWITTER:
            return fetch_twitter(
                url,
                apify_token=self.twitter_apify_token,
                rapidapi_key=self.twitter_rapidapi_key,
            )
        raise ValueError(f"不支持的平台: {platform}（请使用 fetch_article 处理文章）")

    def fetch_article(self, url: str) -> str:
        """返回公众号文章 Markdown 文本。"""
        return fetch_weixin_article(url)
