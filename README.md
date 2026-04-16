# 🎬 OpenClaw Video Parser

<div align="center">

[![Python](https://img.shields.io/badge/Python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

**Multi-platform video content parser and viral analysis engine**

[Features](#-features) • [Quick Start](#-quick-start) • [Architecture](#-architecture) • [API Reference](#-api-reference) • [Contributing](#-contributing)

</div>

---

## 📖 Overview

OpenClaw is a powerful video content analysis toolkit that extracts, processes, and deconstructs viral video content from multiple platforms. Built for content creators, researchers, and marketers who want to understand what makes videos go viral.

### Why OpenClaw?

- 🌐 **Multi-Platform Support** - YouTube, Bilibili, Douyin, Twitter, WeChat
- 🎯 **Viral Analysis** - AI-powered deconstruction of hook strategies and narrative structures
- 🎙️ **Multimodal Processing** - Audio extraction, keyframe detection, ASR transcription
- 🧠 **Smart Routing** - Automatic platform detection and URL normalization
- 📊 **Structured Output** - Clean Pydantic models for easy integration

---

## ✨ Features

### Core Capabilities

| Feature | Description |
|---------|-------------|
| **URL Routing** | Intelligent platform detection from URLs |
| **Metadata Extraction** | Video title, duration, resolution, engagement metrics |
| **Audio Processing** | MP3 extraction with FFmpeg |
| **Keyframe Detection** | Scene-change based frame extraction |
| **ASR Transcription** | Whisper-powered speech-to-text |
| **Vision Analysis** | GPT-4o Vision for visual content understanding |
| **Viral Deconstruction** | AI analysis of hook mechanics and narrative flow |

### Supported Platforms

```python
✅ YouTube          # Full support via yt-dlp
✅ Bilibili (B站)   # Cookie-based authentication
🚧 Douyin (抖音)    # Third-party API integration
🚧 Twitter/X        # API integration
✅ WeChat Articles  # Jina Reader parsing
```

---

## 🚀 Quick Start

### Prerequisites

```bash
# System requirements
- Python 3.8+
- FFmpeg (must be in PATH)
```

### Installation

```bash
# Clone the repository
git clone https://github.com/732352697/openclaw-video-parser---skill-.git
cd openclaw-video-parser

# Install dependencies
pip install -r requirements.txt

# Configure API keys
cp .env.example .env
# Edit .env with your API keys
```

### Basic Usage

```python
from parser import MediaParser

# Initialize parser
parser = MediaParser(
    bilibili_cookies="~/cookies.txt",  # Optional: for private videos
    extract_audio=True,
    extract_frames=True,
    max_frames=20
)

# Parse a video
result = parser.parse("https://www.youtube.com/watch?v=dQw4w9WgXcQ")

# Access results
print(result.video_meta.title)
print(f"Audio: {result.audio_path}")
print(f"Frames: {len(result.keyframe_paths)}")
```

### Advanced: Viral Analysis

```python
from analyzer import analyze_viral_logic

# Full multimodal analysis
report = analyze_viral_logic(
    transcript="[ASR output]",
    visual_description="[Vision API output]",
    model="deepseek-chat"
)

# Get insights
print(report.hook_analysis)        # First 3-5 seconds strategy
print(report.narrative_structure)  # Content flow breakdown
print(report.viral_formula)        # Core viral mechanics
print(report.mirror_topics)        # 3 alternative topic ideas
```

---

## 🏗️ Architecture

### Component Overview

```
┌─────────────────────────────────────────────────────────────┐
│                      MediaParser                            │
│  (Main Orchestrator)                                        │
└────────────┬────────────────────────────────────────────────┘
             │
    ┌────────┴────────┐
    │                 │
    ▼                 ▼
┌─────────┐      ┌──────────┐
│  URL    │      │  Media   │
│ Router  │──────│ Fetcher  │
└─────────┘      └──────────┘
                      │
         ┌────────────┼────────────┐
         │            │            │
         ▼            ▼            ▼
    ┌────────┐  ┌─────────┐  ┌─────────┐
    │ Video  │  │  Audio  │  │ Keyframe│
    │  Meta  │  │Extractor│  │Extractor│
    └────────┘  └─────────┘  └─────────┘
                      │
         ┌────────────┴────────────┐
         │                         │
         ▼                         ▼
    ┌─────────┐              ┌──────────┐
    │   ASR   │              │  Vision  │
    │(Whisper)│              │(GPT-4o)  │
    └─────────┘              └──────────┘
         │                         │
         └────────────┬────────────┘
                      │
                      ▼
              ┌───────────────┐
              │  DeepSeek AI  │
              │ (Viral Logic) │
              └───────────────┘
```

### Data Models

```python
# Unified container for parsed media
class ParsedMedia(BaseModel):
    url: str
    platform: Platform
    media_type: MediaType
    video_meta: Optional[VideoMeta]
    audio_path: Optional[Path]
    keyframe_paths: List[Path]
    markdown_text: Optional[str]
    success: bool
    error_message: Optional[str]

# Viral analysis report
class DeconstructionReport(BaseModel):
    hook_analysis: str           # Opening strategy
    narrative_structure: str     # Content flow
    viral_formula: str           # Core mechanics
    mirror_topics: List[str]     # Alternative ideas
```

---

## 📚 API Reference

### MediaParser

```python
parser = MediaParser(
    bilibili_cookies: Optional[str] = None,
    extract_audio: bool = True,
    extract_frames: bool = True,
    max_frames: int = 20,
    frame_quality: int = 512
)

result = parser.parse(url: str) -> ParsedMedia
```

### Analyzer Functions

```python
# ASR transcription
transcript = transcribe_audio(
    audio_path: Path,
    model: str = "whisper-large-v3-turbo"
) -> str

# Image preprocessing
base64_frames = preprocess_images(
    frame_paths: List[Path],
    max_size: int = 512
) -> List[str]

# Vision analysis
visual_desc = extract_visual_descriptions(
    base64_frames: List[str],
    max_frames: int = 20
) -> str

# Viral deconstruction
report = analyze_viral_logic(
    transcript: str,
    visual_description: str,
    model: str = "deepseek-chat"
) -> DeconstructionReport
```

---

## 🔧 Configuration

### Environment Variables

```bash
# Proxy settings (for Groq API)
HTTPS_PROXY=http://127.0.0.1:7897
HTTP_PROXY=http://127.0.0.1:7897

# ASR (Groq Whisper)
ASR_API_KEY=your-groq-api-key-here

# Vision (Groq/OpenAI)
VISION_API_KEY=your-vision-api-key-here
VISION_BASE_URL=https://api.groq.com/openai/v1

# Text Reasoning (DeepSeek)
TEXT_API_KEY=your-deepseek-api-key-here
TEXT_BASE_URL=https://api.deepseek.com
```

### Cookie Authentication (Bilibili)

```bash
# Export cookies from browser
# Chrome: EditThisCookie extension
# Firefox: cookies.txt extension

# Save to file
~/cookies.txt

# Use in parser
parser = MediaParser(bilibili_cookies="~/cookies.txt")
```

---

## 📊 Output Examples

### Video Metadata

```json
{
  "title": "AI可以帮我做视频吗？OpenClaw 真实体验",
  "duration": 180,
  "resolution": "1920x1080",
  "fps": 30,
  "uploader": "极地手记",
  "upload_date": "2024-03-20",
  "view_count": 125000,
  "like_count": 8500
}
```

### Viral Analysis Report

```json
{
  "hook_analysis": "Opens with provocative question '能用AI自动炒股吗?' creating immediate curiosity gap",
  "narrative_structure": "Problem → Demo → Results → Reflection (classic 4-act structure)",
  "viral_formula": "Combines trending topic (AI) + high-stakes scenario (stock trading) + transparent results",
  "mirror_topics": [
    "AI自动写代码能通过面试吗？",
    "让AI管理我的投资组合30天",
    "AI能替代程序员吗？实测GPT-4编程能力"
  ]
}
```

---

## 🛠️ Development

### Running Tests

```bash
# Stage 1: URL routing and metadata
python test_stage1.py

# Full pipeline test
python test_analyzer.py
```

### Project Structure

```
openclaw-video-parser/
├── models.py              # Pydantic data models
├── url_router.py          # Platform detection
├── media_fetcher.py       # Metadata extraction
├── video_processor.py     # Audio/frame processing
├── parser.py              # Main orchestrator
├── analyzer.py            # Multimodal analysis
├── test_stage1.py         # Basic tests
├── test_analyzer.py       # Full pipeline test
├── requirements.txt       # Dependencies
└── output/                # Generated files
```

---

## 🤝 Contributing

We welcome contributions! Please see our [Contributing Guide](CONTRIBUTING.md) for details.

### Development Setup

```bash
# Fork and clone
git clone https://github.com/YOUR_USERNAME/openclaw-video-parser.git

# Create feature branch
git checkout -b feature/amazing-feature

# Make changes and test
python test_stage1.py

# Commit and push
git commit -m "Add amazing feature"
git push origin feature/amazing-feature
```

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

## 🙏 Acknowledgments

- [yt-dlp](https://github.com/yt-dlp/yt-dlp) - Video metadata extraction
- [FFmpeg](https://ffmpeg.org/) - Audio/video processing
- [OpenAI Whisper](https://github.com/openai/whisper) - Speech recognition
- [DeepSeek](https://www.deepseek.com/) - AI analysis

---

## 📮 Contact

- **Issues**: [GitHub Issues](https://github.com/732352697/openclaw-video-parser---skill-/issues)
- **Email**: chenleyang05@gmail.com

---

<div align="center">

**[⬆ Back to Top](#-openclaw-video-parser)**

Made with ❤️ by the OpenClaw Team

</div>
