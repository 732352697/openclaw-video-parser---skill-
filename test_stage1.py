"""
第一阶段冒烟测试
分三个步骤逐步验证：
  1. URL Router 多平台识别（无网络、无 ffmpeg）
  2. YouTube 元数据抓取（需网络，无需 ffmpeg）
  3. Weixin 文章解析（Jina Reader，需网络）
"""

from __future__ import annotations
import os, sys, textwrap, io

# ── 强制 stdout/stderr 使用 UTF-8（解决 Windows GBK 终端乱码）────────────────
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ── 注入 FFmpeg 路径（winget 安装后 PATH 未刷新时使用）──────────────────────
FFMPEG_BIN = r"C:\Users\Chen\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1-full_build\bin"
if os.path.isdir(FFMPEG_BIN):
    os.environ["PATH"] = FFMPEG_BIN + os.pathsep + os.environ.get("PATH", "")
    print(f"[Env] FFmpeg PATH 已注入: {FFMPEG_BIN}")
else:
    print("[Env] 警告: FFmpeg 路径不存在，跳过注入")

# ── 工作目录切换到项目目录 ─────────────────────────────────────────────────
script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, script_dir)
os.chdir(script_dir)

PASS = "[PASS]"
FAIL = "[FAIL]"
SKIP = "[SKIP]"

# ═══════════════════════════════════════════════════════════════════════════════
# 测试 1: URL Router
# ═══════════════════════════════════════════════════════════════════════════════
def test_url_router():
    print("\n" + "═"*60)
    print("【测试 1】URL Router 平台识别")
    print("═"*60)

    from url_router import URLRouter
    from models import Platform, MediaType

    router = URLRouter()
    cases = [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ",      Platform.YOUTUBE,  MediaType.VIDEO),
        ("https://youtu.be/dQw4w9WgXcQ",                      Platform.YOUTUBE,  MediaType.VIDEO),
        ("https://www.bilibili.com/video/BV1GJ411x7h7",       Platform.BILIBILI, MediaType.VIDEO),
        ("https://b23.tv/AbCdEf",                             Platform.BILIBILI, MediaType.VIDEO),
        ("https://v.douyin.com/iCkxxx/",                      Platform.DOUYIN,   MediaType.VIDEO),
        ("https://x.com/elonmusk/status/1234567890123456789", Platform.TWITTER,  MediaType.VIDEO),
        ("https://mp.weixin.qq.com/s?__biz=xxx&mid=yyy&idx=1",Platform.WEIXIN,   MediaType.ARTICLE),
        ("https://example.com/unknown",                       Platform.UNKNOWN,  MediaType.VIDEO),
    ]

    all_ok = True
    for url, exp_platform, exp_media in cases:
        try:
            r = router.route(url)
            ok = (r.platform == exp_platform and r.media_type == exp_media)
            status = PASS if ok else FAIL
            if not ok:
                all_ok = False
            print(f"  {status}  {exp_platform.value:<10}  {r.canonical_url[:55]}")
            if not ok:
                print(f"          got platform={r.platform} media={r.media_type}")
            # 打印额外提取字段
            if r.extra:
                print(f"          extra={r.extra}")
        except Exception as e:
            all_ok = False
            print(f"  {FAIL}  {url[:55]}  → 异常: {e}")

    return all_ok


# ═══════════════════════════════════════════════════════════════════════════════
# 测试 2: YouTube 元数据（只获取 meta，不下载视频/音频）
# ═══════════════════════════════════════════════════════════════════════════════
def test_youtube_meta():
    print("\n" + "═"*60)
    print("【测试 2】YouTube 元数据抓取（--no-audio --no-frames）")
    print("═"*60)

    from parser import MediaParser

    parser = MediaParser(extract_audio=False, extract_frames=False)
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"  # Rick Astley - Never Gonna Give You Up
    try:
        result = parser.parse(url)
        print(f"  Success    : {result.success}")
        if result.video_meta:
            m = result.video_meta
            print(f"  Title      : {m.title}")
            print(f"  Duration   : {m.duration}s")
            print(f"  Uploader   : {m.uploader}")
            print(f"  Video URL  : {'有' if m.video_url else '无'}")
            print(f"  Audio URL  : {'有' if m.audio_url else '无'}")
        if not result.success:
            print(f"  Error      : {result.error_message}")
        return result.success and result.video_meta is not None
    except Exception as e:
        print(f"  {FAIL} 异常: {e}")
        return False


# ═══════════════════════════════════════════════════════════════════════════════
# 测试 3: 公众号 Jina Reader
# ═══════════════════════════════════════════════════════════════════════════════
def test_weixin_jina():
    print("\n" + "═"*60)
    print("【测试 3】公众号 Jina Reader 解析")
    print("═"*60)

    from media_fetcher import fetch_weixin_article

    # 用一篇公开可访问的微信文章（如无法访问请换成你自己的链接）
    url = "https://mp.weixin.qq.com/s/WpZFkrLuT3FbFlL2vR0g_g"
    try:
        md = fetch_weixin_article(url, timeout=20)
        preview = md[:300].replace("\n", " ")
        print(f"  {PASS}  返回 {len(md)} 字符")
        print(f"  预览: {preview}...")
        return True
    except Exception as e:
        print(f"  {FAIL}  {e}")
        print(f"  提示: 若公众号链接已过期，请替换为有效的 mp.weixin.qq.com URL")
        return False


# ═══════════════════════════════════════════════════════════════════════════════
# 测试 4: FFmpeg 可用性 + 音频提取（短视频）
# ═══════════════════════════════════════════════════════════════════════════════
def test_ffmpeg_and_audio():
    print("\n" + "═"*60)
    print("【测试 4】FFmpeg 可用性 + YouTube 音频提取（18s 短片）")
    print("═"*60)

    import subprocess
    try:
        r = subprocess.run(
            ["ffmpeg", "-version"],
            capture_output=True, text=True, timeout=10,
        )
        ver_line = r.stdout.splitlines()[0] if r.stdout else r.stderr.splitlines()[0]
        print(f"  {PASS}  {ver_line}")
    except FileNotFoundError:
        print(f"  {FAIL}  ffmpeg 未找到，跳过音频提取测试")
        return False
    except Exception as e:
        print(f"  {FAIL}  {e}")
        return False

    from parser import MediaParser
    import tempfile, pathlib

    parser = MediaParser(
        extract_audio=True,
        extract_frames=False,   # 音频测试阶段先不抽帧
    )
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"  # Rick Astley (3:33)
    print(f"  正在下载并提取音频（YouTube 经典视频，约 3 分钟）...")
    try:
        result = parser.parse(url)
        if result.success and result.has_audio():
            sz = result.audio_path.stat().st_size / 1024
            print(f"  {PASS}  audio: {result.audio_path}  ({sz:.1f} KB)")
            return True
        else:
            print(f"  {FAIL}  {result.error_message}")
            return False
    except Exception as e:
        print(f"  {FAIL}  {e}")
        return False


# ═══════════════════════════════════════════════════════════════════════════════
# 主入口
# ═══════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-network", action="store_true", help="只跑无网络的单元测试")
    ap.add_argument("--skip-ffmpeg",  action="store_true", help="跳过 ffmpeg 相关测试")
    args = ap.parse_args()

    results = {}

    results["1_url_router"] = test_url_router()

    if not args.skip_network:
        results["2_youtube_meta"] = test_youtube_meta()
        results["3_weixin_jina"]   = test_weixin_jina()
        if not args.skip_ffmpeg:
            results["4_ffmpeg_audio"] = test_ffmpeg_and_audio()
    else:
        print("\n[--skip-network] 跳过网络测试 2/3/4")
        results["2_youtube_meta"] = None
        results["3_weixin_jina"]   = None
        results["4_ffmpeg_audio"]  = None

    # 汇总
    print("\n" + "═"*60)
    print("测试汇总")
    print("═"*60)
    for name, ok in results.items():
        if ok is None:
            tag = SKIP
        elif ok:
            tag = PASS
        else:
            tag = FAIL
        print(f"  {tag}  {name}")
    print()
    all_pass = all(v for v in results.values() if v is not None)
    sys.exit(0 if all_pass else 1)
