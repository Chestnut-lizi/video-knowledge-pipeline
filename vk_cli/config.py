"""Configuration management — 从环境变量和 .env 加载配置."""
import hashlib
import os
import re
from pathlib import Path
from dotenv import load_dotenv

# 项目根目录 (知识卡片/)
ROOT = Path(__file__).parent.parent

# 加载 .env
load_dotenv(ROOT / ".env")

# ── 路径配置 ──────────────────────────────
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
EXTRACTED_DIR = OUTPUT_DIR / "extracted"
SYNTHESIZED_DIR = OUTPUT_DIR / "synthesized"
SCRIPTS_DIR = OUTPUT_DIR / "scripts"
VIDEO_DIR = OUTPUT_DIR / "video"
STATE_FILE = ROOT / "pipeline_state.json"
URLS_FILE = INPUT_DIR / "video_urls.txt"

# 新增：下载/转录/帧 路径
DOWNLOADS_DIR = OUTPUT_DIR / "downloads"     # 下载的视频/音频
TRANSCRIPTS_DIR = OUTPUT_DIR / "transcripts"  # ASR 逐字稿
FRAMES_DIR = OUTPUT_DIR / "frames"            # 关键帧截图

# ── LLM 配置 ──────────────────────────────
LLM_API_BASE = os.getenv("LLM_API_BASE", "https://api.openai.com/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")

# ── ASR 配置 ──────────────────────────────
WHISPER_MODEL = os.getenv("WHISPER_MODEL", "medium")  # tiny/base/small/medium/large-v3
WHISPER_LANGUAGE = os.getenv("WHISPER_LANGUAGE", None)  # None=自动检测，避免强制zh导致英文词被映射为中文乱码

# ASR 提供商: "local" 用本地 faster-whisper, "cloud" 用硅基流动 API
ASR_PROVIDER = os.getenv("ASR_PROVIDER", "cloud")
# 云端 ASR 模型 (硅基流动): FunAudioLLM/SenseVoiceSmall 或 TeleAI/TeleSpeechASR
ASR_CLOUD_MODEL = os.getenv("ASR_CLOUD_MODEL", "FunAudioLLM/SenseVoiceSmall")
# 云端 ASR API 地址 (兼容 OpenAI 格式)
ASR_CLOUD_API_BASE = os.getenv("ASR_CLOUD_API_BASE", "https://api.siliconflow.cn/v1")

# ── 流水线默认参数 ────────────────────────
DEFAULT_TARGET_DURATION = int(os.getenv("TARGET_DURATION_MINUTES", "30"))
DEFAULT_STYLE = os.getenv("DEFAULT_STYLE", "轻松科普")
DEFAULT_AUDIENCE = os.getenv("DEFAULT_AUDIENCE", "零基础学习者")

# ── 确保目录存在 ──────────────────────────
for _d in [INPUT_DIR, OUTPUT_DIR, EXTRACTED_DIR, SYNTHESIZED_DIR, SCRIPTS_DIR, VIDEO_DIR,
           DOWNLOADS_DIR, TRANSCRIPTS_DIR, FRAMES_DIR]:
    _d.mkdir(parents=True, exist_ok=True)


# ── 统一 Video ID 生成 ───────────────────

def resolve_video_id(url: str) -> str:
    """根据 URL 生成唯一确定的 video_id，全局统一。

    规则（确定性，同一 URL 永远产生同一 ID）：
    - B站:     BV号直接作为ID          (例: BV1Kk9kBAEJv)
    - YouTube: yt_ + 视频ID             (例: yt_dQw4w9WgXcQ)
    - 小红书短链: xhs_ + 路径段          (例: xhs_40SibFqWu5D)
    - 小红书完整: xhs_ + note_id
    - 其他平台: platform_ + URL MD5[:8]
    - 未知:    web_ + URL MD5[:10]
    """
    # 先提取纯 URL（用户可能粘贴了小红书等平台的整段分享文本）
    m = re.search(r'https?://[^\s]+', url)
    if m:
        url = m.group(0).rstrip(';；，,。.')

    u = url.lower()

    # B站: 提取 BV 号 (BV号本身已含 "BV" 前缀)
    if "bilibili.com" in u or "b23.tv" in u:
        m = re.search(r"BV[a-zA-Z0-9]+", url)
        if m:
            return m.group(0)
        return f"bi_{hashlib.md5(url.encode()).hexdigest()[:8]}"

    # YouTube
    if "youtube.com" in u or "youtu.be" in u:
        m = re.search(r"(?:v=|be/)([a-zA-Z0-9_-]{11})", url)
        if m:
            return f"yt_{m.group(1)}"
        return f"yt_{hashlib.md5(url.encode()).hexdigest()[:8]}"

    # 小红书短链: xhslink.com/o/XXXXXXXXXX
    if "xhslink.com" in u:
        parts = url.rstrip("/").split("/")
        path = parts[-1] if parts else ""
        if len(path) >= 6:
            return f"xhs_{path}"
        return f"xhs_{hashlib.md5(url.encode()).hexdigest()[:8]}"

    # 小红书完整
    if "xiaohongshu.com" in u:
        m = re.search(r"/explore/([a-zA-Z0-9]+)", url)
        if m:
            return f"xhs_{m.group(1)}"
        m = re.search(r"/discovery/item/([a-zA-Z0-9]+)", url)
        if m:
            return f"xhs_{m.group(1)}"
        return f"xhs_{hashlib.md5(url.encode()).hexdigest()[:8]}"

    # 抖音
    if "douyin.com" in u or "iesdouyin.com" in u:
        m = re.search(r"/video/(\d+)", url)
        if m:
            return f"dy_{m.group(1)}"
        return f"dy_{hashlib.md5(url.encode()).hexdigest()[:8]}"

    # 微博
    if "weibo.com" in u:
        m = re.search(r"/(\d+)/(\d+)", url)
        if m:
            return f"wb_{m.group(1)}_{m.group(2)}"
        return f"wb_{hashlib.md5(url.encode()).hexdigest()[:8]}"

    # 快手
    if "kuaishou.com" in u:
        m = re.search(r"/short-video/([a-zA-Z0-9]+)", url)
        if m:
            return f"ks_{m.group(1)}"
        return f"ks_{hashlib.md5(url.encode()).hexdigest()[:8]}"

    # 通用回退
    return f"web_{hashlib.md5(url.encode()).hexdigest()[:10]}"
