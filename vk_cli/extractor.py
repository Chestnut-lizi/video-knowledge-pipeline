"""多平台视频知识提取器 — 支持 B站 / 小红书 / YouTube."""
import hashlib
import json
import re
import requests
from pathlib import Path
from datetime import datetime, timezone, timedelta

from .config import EXTRACTED_DIR, URLS_FILE

CST = timezone(timedelta(hours=8))

# ── 平台检测 ──────────────────────────────────────────────

def detect_platform(url: str) -> str:
    """根据 URL 判断所属平台."""
    u = url.lower()
    if "bilibili.com" in u or "b23.tv" in u:
        return "bilibili"
    if "xhslink.com" in u or "xiaohongshu.com" in u:
        return "xiaohongshu"
    if "youtube.com" in u or "youtu.be" in u:
        return "youtube"
    if "douyin.com" in u or "iesdouyin.com" in u:
        return "douyin"
    if "weibo.com" in u:
        return "weibo"
    if "kuaishou.com" in u:
        return "kuaishou"
    # 通用浏览器平台检测（来自 universal_extractor）
    from .universal_extractor import detect_universal_platform
    universal = detect_universal_platform(url)
    if universal:
        return universal
    return "unknown"

def parse_bvid(url: str) -> str | None:
    """从 B站 URL 提取 BV 号."""
    m = re.search(r"BV[a-zA-Z0-9]+", url)
    return m.group(0) if m else None

# ── URL 加载 ──────────────────────────────────────────────

def load_urls() -> list[dict]:
    """从 input/video_urls.txt 加载 URL 列表."""
    if not URLS_FILE.exists():
        return []
    urls = []
    for line in URLS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("http"):
            urls.append({"url": line, "label": "", "platform": detect_platform(line)})
    return urls

# ── B站 提取器 ────────────────────────────────────────────

def extract_bilibili(url: str) -> dict:
    """通过 B站 API 提取视频元数据与模块列表."""
    bvid = parse_bvid(url)
    if not bvid:
        return {"error": f"无法从 URL 解析 BV 号: {url}"}

    api = f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": "https://www.bilibili.com/",
    }

    try:
        resp = requests.get(api, headers=headers, timeout=15)
        data = resp.json()
    except Exception as e:
        return {"error": f"B站 API 请求失败: {e}"}

    if data["code"] != 0:
        return {"error": f"B站 API 错误: {data.get('message', 'unknown')}"}

    v = data["data"]
    desc = v.get("desc", "")
    has_subtitles = len(v.get("subtitle", {}).get("list", [])) > 0

    # ── 从简介中提取模块编号 ──
    knowledge_points = []
    module_pattern = re.findall(r"(\d+)[\.\、\s]*([^，,。.\d]+)", desc)

    if module_pattern:
        for i, (num, name) in enumerate(module_pattern):
            knowledge_points.append({
                "id": f"kp_{bvid}_{i+1:03d}",
                "title": f"模块{num}：{name.strip()}",
                "content": f"Codex 的「{name.strip()}」功能模块。详细操作见原视频。",
                "keywords": [name.strip()],
                "source_type": "api",
                "confidence": 0.40,
            })
    else:
        knowledge_points.append({
            "id": f"kp_{bvid}_001",
            "title": v["title"],
            "content": desc[:500] if desc else v["title"],
            "keywords": [],
            "source_type": "api",
            "confidence": 0.40,
        })

    return {
        "source": {
            "url": url,
            "platform": "bilibili",
            "video_id": bvid,
            "title": v["title"],
            "author": v["owner"]["name"],
            "duration_seconds": v["duration"],
            "description": desc,
            "publish_date": datetime.fromtimestamp(v["pubdate"], CST).strftime("%Y-%m-%d"),
            "tags": [],
            "has_subtitles": has_subtitles,
        },
        "knowledge_points": knowledge_points,
        "raw_transcript": "",
        "quality_note": (
            "元数据层提取：基于B站API视频简介，非视频口播内容。"
            + ("含CC字幕。" if has_subtitles else "无CC字幕，需ASR(Whisper)获取转录。")
        ),
        "extraction_metadata": {
            "extracted_at": datetime.now(CST).isoformat(),
            "method": "api",
            "extraction_level": "subtitle" if has_subtitles else "metadata_only",
            "language": "zh-CN",
        },
    }

# ── 小红书 提取器 ─────────────────────────────────────────

def extract_xiaohongshu(url: str) -> dict:
    """从小红书笔记中提取完整内容（浏览器自动化）。

    使用 Playwright 无头 Edge 浏览器：
    1. 打开页面等待 JS 渲染
    2. 提取视频直链 + 下载
    3. 提取标题/正文/作者
    4. 截图保存关键帧

    若浏览器不可用，回退到基础 HTTP 提取。
    """
    # 优先尝试浏览器自动化提取
    try:
        from .universal_extractor import extract_universal
        result = extract_universal(url)
        if "error" not in result:
            vid = result.get("video_id", resolve_video_id(url))
            return {
                "source": {
                    "url": url,
                    "platform": "xiaohongshu",
                    "video_id": vid,
                    "title": result.get("title", "小红书笔记"),
                    "author": "未知",
                    "duration_seconds": 0,
                    "description": "",
                    "tags": [],
                },
                "knowledge_points": [{
                    "id": f"kp_{vid}_001",
                    "title": result.get("title", "未知"),
                    "content": result.get("title", ""),
                    "keywords": [],
                    "source_type": "browser_automation",
                    "confidence": 0.65,
                    "source_url": url,
                }],
                "raw_transcript": "",
                "quality_note": (
                    "浏览器自动化提取：已通过 Playwright 获取页面完整内容。"
                    + ("已下载视频，可进行 ASR 转写。" if result.get("video_path") else "未获取到视频文件。")
                ),
                "extraction_metadata": {
                    "extracted_at": datetime.now(CST).isoformat(),
                    "method": "browser_automation",
                    "extraction_level": "full_content",
                    "language": "zh-CN",
                    "has_video": result.get("video_path") is not None,
                    "video_path": result.get("video_path"),
                    "audio_path": result.get("audio_path"),
                },
            }
    except ImportError:
        print("  ⚠ Playwright 未安装，回退到基础 HTTP 提取...")
    except Exception as e:
        print(f"  ⚠ 浏览器提取失败: {e}，回退到基础 HTTP 提取...")

    # 回退：基础 HTTP 提取（仅元数据）
    return extract_xiaohongshu_basic(url)


def extract_xiaohongshu_basic(url: str) -> dict:
    """基础 HTTP 提取（仅元数据）— 浏览器不可用时的回退方案."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Mobile/15E148 Safari/604.1"
        ),
        "Accept": "text/html,application/xhtml+xml",
    }

    try:
        resp = requests.get(url, headers=headers, timeout=15, allow_redirects=True)
        html = resp.text

        title = None
        og_match = re.search(r'<meta[^>]*property="og:title"[^>]*content="([^"]+)"', html)
        if og_match:
            title = og_match.group(1).strip()
        if not title or title == "小红书":
            t_match = re.search(r"<title[^>]*>([^<]+)</title>", html)
            if t_match:
                raw = t_match.group(1).strip()
                raw = re.sub(r"\s*[-–—|]\s*小红书.*$", "", raw)
                if raw and raw != "小红书":
                    title = raw
        if not title or title == "小红书" or len(title) < 4:
            title = f"小红书笔记 ({resp.url[:60]})"
    except Exception as e:
        return {"error": f"小红书抓取失败: {e}", "url": url}

    from .config import resolve_video_id
    video_id = resolve_video_id(url)
    return {
        "source": {
            "url": url,
            "platform": "xiaohongshu",
            "video_id": video_id,
            "title": title,
            "author": "未知",
            "duration_seconds": 0,
            "description": "",
            "tags": [],
        },
        "knowledge_points": [{
            "id": f"kp_{video_id}",
            "title": title,
            "content": f"小红书笔记「{title}」。完整内容需 JS 渲染获取。",
            "keywords": [],
            "source_type": "web",
            "confidence": 0.30,
            "source_url": url,
        }],
        "raw_transcript": "",
        "quality_note": "元数据层提取(回退)：小红书需JS渲染，仅获取页面标题。建议安装 playwright 获取完整内容。",
        "extraction_metadata": {
            "extracted_at": datetime.now(CST).isoformat(),
            "method": "web",
            "extraction_level": "metadata_only",
            "language": "zh-CN",
        },
    }

# ── 批量提取 ──────────────────────────────────────────────

def extract_unknown(url: str) -> dict:
    """未知平台通用提取器 — 先用浏览器自动化，回退到 yt-dlp."""
    try:
        from .universal_extractor import extract_universal
        result = extract_universal(url)
        if "error" not in result:
            from .config import resolve_video_id
            vid = result.get("video_id", resolve_video_id(url))
            return {
                "source": {
                    "url": url,
                    "platform": result.get("platform", "unknown"),
                    "video_id": vid,
                    "title": result.get("title", url[:60]),
                    "author": "未知",
                    "duration_seconds": 0,
                    "description": "",
                    "tags": [],
                },
                "knowledge_points": [{
                    "id": f"kp_{vid}_001",
                    "title": result.get("title", "未知"),
                    "content": result.get("title", ""),
                    "keywords": [],
                    "source_type": "browser_automation",
                    "confidence": 0.50,
                    "source_url": url,
                }],
                "raw_transcript": "",
                "quality_note": (
                    f"通用浏览器提取（{result.get('platform', 'unknown')}）。"
                    + ("已下载视频。" if result.get("video_path") else "未获取到视频。")
                ),
                "extraction_metadata": {
                    "extracted_at": datetime.now(CST).isoformat(),
                    "method": "browser_automation",
                    "extraction_level": "full_content",
                    "language": "zh-CN",
                    "has_video": result.get("video_path") is not None,
                    "video_path": result.get("video_path"),
                },
            }
        return {"error": result.get("error", "未知错误"), "url": url}
    except ImportError:
        print("  ⚠ Playwright 未安装，无法提取该平台")
    except Exception as e:
        print(f"  ⚠ 通用提取失败: {e}")
    return {"error": "不支持的平台且浏览器提取不可用", "url": url}


EXTRACTORS = {
    "bilibili": extract_bilibili,
    "xiaohongshu": extract_xiaohongshu,
    "douyin": extract_unknown,
    "weibo": extract_unknown,
    "kuaishou": extract_unknown,
    "unknown": extract_unknown,
}

def extract_all(urls: list[dict] = None) -> list[Path]:
    """批量提取所有 URL 并保存为 JSON，返回文件路径列表."""
    if urls is None:
        urls = load_urls()

    output_files = []

    for item in urls:
        url = item["url"]
        platform = item.get("platform") or detect_platform(url)
        extractor = EXTRACTORS.get(platform)

        if extractor is None:
            print(f"  ⚠ 不支持的平台: {platform} | {url[:60]}")
            continue

        print(f"  📥 [{platform}] {url[:60]}...")
        result = extractor(url)

        if "error" in result:
            print(f"    ⚠ {result['error']}")
            continue

        vid = result["source"]["video_id"]
        filepath = EXTRACTED_DIR / f"{vid}_knowledge.json"
        filepath.write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        output_files.append(filepath)
        print(f"    ✅ → {filepath.name}")

    return output_files
