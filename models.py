"""
ParsedMedia 数据模型 - 所有解析结果的统一容器
"""

from __future__ import annotations

from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class Platform(str, Enum):
    YOUTUBE = "youtube"
    BILIBILI = "bilibili"
    DOUYIN = "douyin"
    TWITTER = "twitter"
    WEIXIN = "weixin"       # 微信公众号
    UNKNOWN = "unknown"


class MediaType(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"
    ARTICLE = "article"


class VideoMeta(BaseModel):
    """原始视频元数据"""
    title: str = ""
    duration: float | None = None           # 秒
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_url: str | None = None            # 直链（临时有效）
    audio_url: str | None = None            # 分离的音轨直链
    http_headers: dict[str, str] = Field(default_factory=dict)  # 下载时需要的请求头
    thumbnail_url: str | None = None
    uploader: str | None = None
    upload_date: str | None = None          # YYYYMMDD
    view_count: int | None = None
    like_count: int | None = None
    description: str | None = None
    raw: dict[str, Any] = Field(default_factory=dict)  # yt-dlp / API 原始返回


class ParsedMedia(BaseModel):
    """解析结果的统一容器"""

    # ── 基础信息 ──────────────────────────────────────────
    url: str
    platform: Platform
    media_type: MediaType

    # ── 文本内容 ──────────────────────────────────────────
    markdown_text: str | None = None        # 公众号文章 / 视频描述

    # ── 音频 ──────────────────────────────────────────────
    audio_path: Path | None = None          # 提取后的 temp.mp3 绝对路径

    # ── 视频关键帧 ────────────────────────────────────────
    keyframe_paths: list[Path] = Field(default_factory=list)   # 抽帧图片列表
    keyframe_dir: Path | None = None        # 帧图片所在临时目录

    # ── 元数据 ────────────────────────────────────────────
    video_meta: VideoMeta | None = None

    # ── 状态 ──────────────────────────────────────────────
    success: bool = True
    error_message: str | None = None

    class Config:
        arbitrary_types_allowed = True      # 允许 Path 等非 Pydantic 原生类型

    # ── 工具方法 ──────────────────────────────────────────
    def has_audio(self) -> bool:
        return self.audio_path is not None and self.audio_path.exists()

    def has_keyframes(self) -> bool:
        return len(self.keyframe_paths) > 0

    def has_text(self) -> bool:
        return bool(self.markdown_text)

    def summary(self) -> str:
        """打印可读摘要"""
        lines = [
            f"Platform  : {self.platform.value}",
            f"MediaType : {self.media_type.value}",
            f"URL       : {self.url}",
            f"Success   : {self.success}",
        ]
        if self.video_meta:
            lines.append(f"Title     : {self.video_meta.title}")
            lines.append(f"Duration  : {self.video_meta.duration}s")
        if self.audio_path:
            lines.append(f"Audio     : {self.audio_path}")
        if self.keyframe_paths:
            lines.append(f"Keyframes : {len(self.keyframe_paths)} frames")
        if self.markdown_text:
            lines.append(f"Text Len  : {len(self.markdown_text)} chars")
        if self.error_message:
            lines.append(f"Error     : {self.error_message}")
        return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# 爆款拆解报告模型
# ─────────────────────────────────────────────────────────────────────────────

class MirrorTopic(BaseModel):
    """对标爆款选题"""
    title: str = Field(description="选题标题")
    outline: str = Field(description="一句话大纲")


class DeconstructionReport(BaseModel):
    """爆款视频拆解报告"""

    hook_analysis: str = Field(description="Hook 钩子分析：前 3-5 秒如何利用画面和台词留住观众")
    narrative_structure: str = Field(description="叙事与情绪结构：内容如何推进，痛点/爽点/价值点在哪")
    viral_formula: str = Field(description="核心爆款公式：总结该视频的底层逻辑")
    mirror_topics: list[MirrorTopic] = Field(
        description="同级选题镜像：3 个基于爆款公式的全新对标选题",
        min_length=3,
        max_length=3
    )

    def summary(self) -> str:
        """打印可读摘要"""
        lines = [
            "=" * 60,
            "[*] Hook 钩子分析",
            "=" * 60,
            self.hook_analysis,
            "",
            "=" * 60,
            "[*] 叙事与情绪结构",
            "=" * 60,
            self.narrative_structure,
            "",
            "=" * 60,
            "[*] 核心爆款公式",
            "=" * 60,
            self.viral_formula,
            "",
            "=" * 60,
            "[*] 同级选题镜像",
            "=" * 60,
        ]
        for i, topic in enumerate(self.mirror_topics, 1):
            lines.append(f"\n{i}. {topic.title}")
            lines.append(f"   {topic.outline}")
        return "\n".join(lines)
