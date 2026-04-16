"""
URL 解析路由器 - 根据 URL 自动识别平台，返回平台枚举与规范化 URL
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse, parse_qs

from models import MediaType, Platform


# ── 平台匹配规则 ──────────────────────────────────────────────────────────────

_RULES: list[tuple[Platform, re.Pattern[str]]] = [
    # YouTube  ---------------------------------------------------------------
    (Platform.YOUTUBE, re.compile(
        r"(?:https?://)?(?:www\.|m\.|music\.)?"
        r"(?:youtube\.com|youtu\.be)",
        re.IGNORECASE,
    )),
    # B 站 -------------------------------------------------------------------
    (Platform.BILIBILI, re.compile(
        r"(?:https?://)?(?:www\.|m\.)?"
        r"(?:bilibili\.com|b23\.tv)",
        re.IGNORECASE,
    )),
    # 抖音 -------------------------------------------------------------------
    (Platform.DOUYIN, re.compile(
        r"(?:https?://)?(?:www\.|v\.|vm\.)?"
        r"(?:douyin\.com|iesdouyin\.com)",
        re.IGNORECASE,
    )),
    # 推特 / X ---------------------------------------------------------------
    (Platform.TWITTER, re.compile(
        r"(?:https?://)?(?:www\.)?"
        r"(?:twitter\.com|x\.com|t\.co)",
        re.IGNORECASE,
    )),
    # 微信公众号 (mp.weixin.qq.com) ------------------------------------------
    (Platform.WEIXIN, re.compile(
        r"(?:https?://)?"
        r"mp\.weixin\.qq\.com",
        re.IGNORECASE,
    )),
]


@dataclass
class RouteResult:
    platform: Platform
    media_type: MediaType
    canonical_url: str          # 经过规范化的 URL（保留核心参数）
    extra: dict                 # 额外解析出的字段，如 video_id、bvid 等


class URLRouter:
    """
    URL 路由器

    用法::

        router = URLRouter()
        result = router.route("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        print(result.platform)   # Platform.YOUTUBE
        print(result.extra)      # {'video_id': 'dQw4w9WgXcQ'}
    """

    # 每个平台对应的媒体类型（公众号为文章，其余为视频）
    _DEFAULT_MEDIA_TYPE: dict[Platform, MediaType] = {
        Platform.YOUTUBE:  MediaType.VIDEO,
        Platform.BILIBILI: MediaType.VIDEO,
        Platform.DOUYIN:   MediaType.VIDEO,
        Platform.TWITTER:  MediaType.VIDEO,
        Platform.WEIXIN:   MediaType.ARTICLE,
        Platform.UNKNOWN:  MediaType.VIDEO,
    }

    def route(self, url: str) -> RouteResult:
        """
        识别平台并返回路由结果。

        :param url: 用户输入的原始 URL
        :returns: RouteResult
        :raises ValueError: 若 URL 格式不合法
        """
        url = url.strip()
        if not url:
            raise ValueError("URL 不能为空")

        # 补全协议头（方便后续 urlparse）
        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        parsed = urlparse(url)
        if not parsed.netloc:
            raise ValueError(f"无法解析 URL 的域名部分: {url!r}")

        platform = self._detect_platform(url)
        media_type = self._DEFAULT_MEDIA_TYPE[platform]
        canonical, extra = self._canonicalize(url, parsed, platform)

        return RouteResult(
            platform=platform,
            media_type=media_type,
            canonical_url=canonical,
            extra=extra,
        )

    # ── 私有方法 ────────────────────────────────────────────────────────────

    @staticmethod
    def _detect_platform(url: str) -> Platform:
        for platform, pattern in _RULES:
            if pattern.search(url):
                return platform
        return Platform.UNKNOWN

    @staticmethod
    def _canonicalize(
        url: str,
        parsed,
        platform: Platform,
    ) -> tuple[str, dict]:
        """
        提取关键参数，返回 (规范化URL, 额外字段)。
        规范化 URL 去除追踪参数，只保留视频 ID 所需的最小参数集。
        """
        extra: dict = {}

        # ── YouTube ──────────────────────────────────────────────────────────
        if platform == Platform.YOUTUBE:
            qs = parse_qs(parsed.query)
            # 短链 youtu.be/<id>
            if "youtu.be" in parsed.netloc:
                vid = parsed.path.lstrip("/").split("/")[0]
            else:
                vid = (qs.get("v") or [""])[0]
            extra["video_id"] = vid
            canonical = f"https://www.youtube.com/watch?v={vid}" if vid else url
            return canonical, extra

        # ── B 站 ─────────────────────────────────────────────────────────────
        if platform == Platform.BILIBILI:
            # 匹配 BV 号或 av 号
            bv_match = re.search(r"(BV[A-Za-z0-9]+)", url, re.IGNORECASE)
            av_match = re.search(r"/av(\d+)", url, re.IGNORECASE)
            if bv_match:
                bvid = bv_match.group(1)
                extra["bvid"] = bvid
                canonical = f"https://www.bilibili.com/video/{bvid}"
            elif av_match:
                avid = av_match.group(1)
                extra["avid"] = avid
                canonical = f"https://www.bilibili.com/video/av{avid}"
            else:
                # b23.tv 短链 — 原样返回，让 yt-dlp 自行重定向
                canonical = url
            return canonical, extra

        # ── 抖音 ─────────────────────────────────────────────────────────────
        if platform == Platform.DOUYIN:
            # 抖音短链形如 https://v.douyin.com/XXXXXX/
            short_match = re.search(r"v\.douyin\.com/([^/?#]+)", url)
            if short_match:
                extra["short_id"] = short_match.group(1)
            vid_match = re.search(r"/video/(\d+)", url)
            if vid_match:
                extra["video_id"] = vid_match.group(1)
            return url, extra

        # ── 推特 ─────────────────────────────────────────────────────────────
        if platform == Platform.TWITTER:
            status_match = re.search(r"/status/(\d+)", url)
            if status_match:
                extra["tweet_id"] = status_match.group(1)
            canonical = re.sub(r"\?.*$", "", url)  # 去除 UTM 参数
            return canonical, extra

        # ── 公众号 ───────────────────────────────────────────────────────────
        if platform == Platform.WEIXIN:
            qs = parse_qs(parsed.query)
            extra["__biz"] = (qs.get("__biz") or [""])[0]
            extra["mid"]    = (qs.get("mid") or [""])[0]
            extra["idx"]    = (qs.get("idx") or [""])[0]
            # 去掉 sn/scene 等追踪参数，只保留文章定位参数
            canonical = (
                f"https://mp.weixin.qq.com/s?"
                f"__biz={extra['__biz']}&mid={extra['mid']}&idx={extra['idx']}"
            )
            return canonical, extra

        # ── UNKNOWN ──────────────────────────────────────────────────────────
        return url, extra
