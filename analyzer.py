"""
多模态拆解与分析模块
- ASR 语音转写（Whisper）
- 图像预处理（PIL 压缩 + Base64）
- 爆款基因拆解器（GPT-4o Vision + Structured Outputs）
"""

from __future__ import annotations

import base64
import io
import logging
import os
from pathlib import Path

import httpx
from openai import OpenAI
from PIL import Image

from models import DeconstructionReport

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# 多模型路由架构：
#   asr_client    (Groq whisper-large-v3)  ← ASR_API_KEY + ASR_BASE_URL
#   vision_client (中继 gpt-5.4-mini)     ← VISION_API_KEY + VISION_BASE_URL
#   text_client   (DeepSeek)              ← TEXT_API_KEY + TEXT_BASE_URL
# ─────────────────────────────────────────────────────────────────────────────

def _make_asr_client() -> OpenAI:
    """
    创建 ASR 专用客户端（Groq whisper-large-v3，免费）。
    读取环境变量：ASR_API_KEY, ASR_BASE_URL (可选，默认 https://api.groq.com/openai/v1)
    """
    api_key = os.environ.get("ASR_API_KEY")
    base_url = os.environ.get("ASR_BASE_URL") or "https://api.groq.com/openai/v1"

    proxy_url = (
        os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
        or os.environ.get("ALL_PROXY") or os.environ.get("all_proxy")
    )

    kwargs: dict = {"api_key": api_key} if api_key else {}
    kwargs["base_url"] = base_url
    logger.info("[ASRClient] base_url: %s", base_url)
    if proxy_url:
        kwargs["http_client"] = httpx.Client(proxy=proxy_url)
        logger.info("[ASRClient] 代理: %s", proxy_url)

    return OpenAI(**kwargs)


def _make_vision_client() -> OpenAI:
    """
    创建 Vision 专用客户端（支持图像理解，如中继 gpt-5.4-mini）。
    读取环境变量：VISION_API_KEY, VISION_BASE_URL (可选)
    兼容旧变量名 MULTIMODAL_API_KEY / MULTIMODAL_BASE_URL
    """
    api_key = os.environ.get("VISION_API_KEY") or os.environ.get("MULTIMODAL_API_KEY")
    base_url = (
        os.environ.get("VISION_BASE_URL")
        or os.environ.get("MULTIMODAL_BASE_URL")
        or None
    )

    proxy_url = (
        os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
        or os.environ.get("ALL_PROXY") or os.environ.get("all_proxy")
    )

    kwargs: dict = {"api_key": api_key} if api_key else {}
    if base_url:
        kwargs["base_url"] = base_url
        logger.info("[VisionClient] base_url: %s", base_url)
    if proxy_url:
        kwargs["http_client"] = httpx.Client(proxy=proxy_url)
        logger.info("[VisionClient] 代理: %s", proxy_url)

    return OpenAI(**kwargs)


def _make_multimodal_client() -> OpenAI:
    """向后兼容别名，返回 Vision 客户端。"""
    return _make_vision_client()


def _make_text_client() -> OpenAI:
    """
    创建纯文本推理客户端（如 DeepSeek）。
    读取环境变量：TEXT_API_KEY, TEXT_BASE_URL (可选)
    """
    api_key = os.environ.get("TEXT_API_KEY")
    base_url = os.environ.get("TEXT_BASE_URL") or None

    proxy_url = (
        os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
        or os.environ.get("ALL_PROXY") or os.environ.get("all_proxy")
    )

    kwargs: dict = {"api_key": api_key} if api_key else {}
    if base_url:
        kwargs["base_url"] = base_url
        logger.info("[TextClient] base_url: %s", base_url)
    if proxy_url:
        kwargs["http_client"] = httpx.Client(proxy=proxy_url)
        logger.info("[TextClient] 代理: %s", proxy_url)

    return OpenAI(**kwargs)


# ─────────────────────────────────────────────────────────────────────────────
# ASR 语音转写（Whisper）
# ─────────────────────────────────────────────────────────────────────────────

def transcribe_audio(
    audio_path: str | Path,
    *,
    client: OpenAI | None = None,
    model: str = "whisper-large-v3-turbo",
    language: str = "zh",
) -> str:
    """
    使用 Groq Whisper API 将音频转写为文本。
    直接用 requests 发送 multipart，兼容代理下的大文件上传。

    :param audio_path: 音频文件路径（MP3/M4A/WAV 等）
    :param client:     保留参数（兼容接口，内部不使用）
    :param model:      Whisper 模型（Groq: whisper-large-v3-turbo）
    :param language:   语言代码（默认 "zh" 中文）
    :returns:          转写的完整文本
    :raises RuntimeError: 转写失败时抛出
    """
    import requests as _requests

    audio_path = Path(audio_path)
    if not audio_path.exists():
        raise FileNotFoundError(f"音频文件不存在: {audio_path}")

    api_key  = os.environ.get("ASR_API_KEY") or ""
    base_url = (os.environ.get("ASR_BASE_URL") or "https://api.groq.com/openai/v1").rstrip("/")
    proxy_url = (
        os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
    )
    proxies = {"https": proxy_url, "http": proxy_url} if proxy_url else None

    logger.info("[ASR] 正在转写音频: %s (model=%s)", audio_path.name, model)

    try:
        with open(audio_path, "rb") as audio_file:
            resp = _requests.post(
                f"{base_url}/audio/transcriptions",
                headers={"Authorization": f"Bearer {api_key}"},
                files={"file": (audio_path.name, audio_file, "audio/mpeg")},
                data={"model": model, "language": language, "response_format": "text"},
                proxies=proxies,
                timeout=120,
            )
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        transcript = resp.text.strip()
        logger.info("[ASR] 转写完成，文本长度: %d 字符", len(transcript))
        return transcript
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"[ASR] 转写失败: {exc}") from exc


# ─────────────────────────────────────────────────────────────────────────────
# 图像预处理与 Base64 编码（Token 优化）
# ─────────────────────────────────────────────────────────────────────────────

def preprocess_images(
    image_paths: list[Path],
    *,
    max_size: int = 512,
    quality: int = 85,
) -> list[str]:
    """
    将图片列表压缩为 JPEG 并转换为 Base64 编码。

    优化策略：
    1. 等比例缩放至最大边长不超过 max_size（默认 512px）
    2. 转换为 JPEG 格式（相比 PNG 显著减少体积）
    3. Base64 编码供 Vision API 使用

    :param image_paths: PNG/JPEG 图片路径列表
    :param max_size:    最大边长限制（像素）
    :param quality:     JPEG 质量（1-100，默认 85）
    :returns:           Base64 编码字符串列表
    """
    base64_images: list[str] = []

    for img_path in image_paths:
        try:
            # 加载图片
            with Image.open(img_path) as img:
                # 转换为 RGB（JPEG 不支持透明通道）
                if img.mode != "RGB":
                    img = img.convert("RGB")

                # 等比例缩放
                width, height = img.size
                if max(width, height) > max_size:
                    scale = max_size / max(width, height)
                    new_size = (int(width * scale), int(height * scale))
                    img = img.resize(new_size, Image.Resampling.LANCZOS)
                    logger.debug(
                        "[Image] %s 缩放: %dx%d → %dx%d",
                        img_path.name,
                        width,
                        height,
                        new_size[0],
                        new_size[1],
                    )

                # 转为 JPEG 并编码为 Base64
                buffer = io.BytesIO()
                img.save(buffer, format="JPEG", quality=quality, optimize=True)
                buffer.seek(0)
                b64_str = base64.b64encode(buffer.read()).decode("utf-8")
                base64_images.append(b64_str)

        except Exception as exc:
            logger.warning("[Image] 处理 %s 失败，跳过: %s", img_path.name, exc)
            continue

    logger.info(
        "[Image] 预处理完成: %d 张图片 → %d 张 Base64",
        len(image_paths),
        len(base64_images),
    )
    return base64_images


# ─────────────────────────────────────────────────────────────────────────────
# 视觉翻译器（Vision-to-Text）
# ─────────────────────────────────────────────────────────────────────────────

def extract_visual_descriptions(
    base64_frames: list[str],
    *,
    client: OpenAI | None = None,
    model: str = "meta-llama/llama-4-scout-17b-16e-instruct",
    max_frames: int = 20,
) -> str:
    """
    使用 Vision 模型将关键帧图片转换为文本描述（视觉翻译器）。

    :param base64_frames: Base64 编码的关键帧列表
    :param client:        可选，传入已初始化的 OpenAI 客户端
    :param model:         Vision 模型名称（默认 meta-llama/llama-4-scout，Groq 免费）
    :param max_frames:    最多使用的帧数（防止 token 超限）
    :returns:             视频画面的时间线文本描述
    :raises RuntimeError: API 调用失败时抛出
    """
    if client is None:
        client = _make_vision_client()  # 使用 Vision 专用客户端

    # Token 优化：限制关键帧数量
    if len(base64_frames) > max_frames:
        step = len(base64_frames) / max_frames
        sampled = [base64_frames[int(i * step)] for i in range(max_frames)]
        base64_frames = sampled
        logger.info("[Vision] 采样关键帧: 原始 %d → 降采样 %d", len(base64_frames), max_frames)

    # 硬编码的视觉分析提示词
    system_prompt = """你是一个专业的短视频拉片助理。请按顺序观察这些视频关键帧，用时间线的方式详细描述视频的画面变化、转场特效、人物动作和视觉 Hook。

输出格式要求：
- 按帧序号描述（第1帧、第2帧...）
- 重点关注：画面构图、文字标题、人物表情动作、视觉特效、转场方式
- 用简洁专业的语言，不要主观评价，只描述客观画面
- 最终输出一段连贯的纯文本描述"""

    # 构建消息内容
    user_content: list[dict] = [
        {"type": "text", "text": f"以下是视频的 {len(base64_frames)} 个关键帧画面："}
    ]

    for i, b64_img in enumerate(base64_frames, 1):
        user_content.append(
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"}}
        )
        user_content.append({"type": "text", "text": f"[第 {i} 帧]"})

    logger.info("[Vision] 正在调用 %s 提取视觉描述...", model)

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            temperature=0.3,  # 降低温度，确保描述客观准确
            max_tokens=2000,
        )

        visual_description = response.choices[0].message.content or ""
        logger.info("[Vision] 视觉描述完成，文本长度: %d 字符", len(visual_description))
        return visual_description

    except Exception as exc:
        raise RuntimeError(f"[Vision] 视觉描述提取失败: {exc}") from exc


# ─────────────────────────────────────────────────────────────────────────────
# 爆款基因拆解器（纯文本推理）
# ─────────────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """你是一个顶级的短视频爆款拆解专家、AI Agent 架构师和新媒体操盘手。你需要结合我提供的【视频逐字稿】和【画面视觉描述】，输出深度拆解报告。

请分析并输出：

1. Hook 钩子: 前 3-5 秒如何利用画面和台词留住观众？

2. 叙事与情绪结构: 内容是如何推进的？痛点、爽点或干货价值点在哪里？

3. 核心爆款公式: 总结该视频的底层逻辑（如：猎奇引入+硬核技术降维解释+转化引导）。

4. 同级选题镜像: 基于此爆款公式，结合 AI 智能体开发、企业级 RAG 知识库搭建、AI 工具实战演练等方向，为我生成 3 个全新的对标爆款选题及一句话大纲。"""


def analyze_viral_logic(
    transcript: str,
    visual_description: str,
    *,
    client: OpenAI | None = None,
    model: str = "deepseek-chat",
) -> DeconstructionReport:
    """
    调用纯文本推理模型（DeepSeek）进行爆款基因拆解。

    使用 JSON 格式化 prompt 确保返回严格的 JSON 结构。

    :param transcript:         语音转写的逐字稿（真实 ASR 结果）
    :param visual_description: 视觉描述文本（Vision-to-Text 结果）
    :param client:             可选，传入已初始化的 OpenAI 客户端
    :param model:              模型名称（默认 deepseek-chat）
    :returns:                  DeconstructionReport 实例
    :raises RuntimeError:      API 调用失败时抛出
    """
    if client is None:
        client = _make_text_client()  # 使用纯文本推理客户端

    # JSON Schema 提示（确保 DeepSeek 返回正确格式）
    json_schema_hint = """
请严格按照以下 JSON 格式输出，不要输出任何额外内容：
{
  "hook_analysis": "（Hook 钩子分析文本）",
  "narrative_structure": "（叙事与情绪结构文本）",
  "viral_formula": "（核心爆款公式文本）",
  "mirror_topics": [
    {"title": "选题标题1", "outline": "一句话大纲1"},
    {"title": "选题标题2", "outline": "一句话大纲2"},
    {"title": "选题标题3", "outline": "一句话大纲3"}
  ]
}"""

    # 拼接真实的多模态数据为纯文本
    user_content = f"""**【视频逐字稿】**

{transcript}

---

**【画面视觉描述】**

{visual_description}

---

{json_schema_hint}"""

    logger.info("[Analyzer] 正在调用 %s 进行拆解分析...", model)

    try:
        import json as _json

        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            temperature=0.7,
        )

        raw_text = response.choices[0].message.content or ""

        # 提取 JSON 块
        start = raw_text.find("{")
        end = raw_text.rfind("}") + 1
        if start == -1 or end == 0:
            raise RuntimeError(f"返回内容中未找到 JSON: {raw_text[:200]}")

        data = _json.loads(raw_text[start:end])
        report = DeconstructionReport(**data)

        logger.info("[Analyzer] 拆解分析完成")
        return report

    except Exception as exc:
        raise RuntimeError(f"[Analyzer] API 调用失败: {exc}") from exc


# ─────────────────────────────────────────────────────────────────────────────
# CLI 入口（方便测试）
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    ap = argparse.ArgumentParser(description="爆款视频多模态拆解器")
    ap.add_argument("audio", help="音频文件路径（MP3）")
    ap.add_argument("frames_dir", help="关键帧图片目录")
    ap.add_argument("--model", default="gpt-4o", help="OpenAI 模型名称")
    ap.add_argument("--max-frames", type=int, default=20, help="最多使用的帧数")
    args = ap.parse_args()

    # 1. ASR 转写
    print("\n" + "=" * 60)
    print("📢 正在进行 ASR 语音转写...")
    print("=" * 60)
    transcript = transcribe_audio(args.audio)
    print(f"\n转写结果（前 200 字符）:\n{transcript[:200]}...\n")

    # 2. 图片预处理
    print("=" * 60)
    print("🖼️  正在预处理关键帧图片...")
    print("=" * 60)
    frames_dir = Path(args.frames_dir)
    image_paths = sorted(frames_dir.glob("*.png"))
    if not image_paths:
        print(f"错误：未在 {frames_dir} 找到 PNG 图片")
        sys.exit(1)
    base64_frames = preprocess_images(image_paths)

    # 3. 爆款拆解
    print("\n" + "=" * 60)
    print("🧬 正在进行爆款基因拆解...")
    print("=" * 60)
    report = analyze_viral_logic(
        transcript,
        base64_frames,
        model=args.model,
        max_frames=args.max_frames,
    )

    # 4. 输出报告
    print("\n" + report.summary())
    print("\n" + "=" * 60)
    print("✅ 拆解完成！")
    print("=" * 60)
