"""通用视频提取器 — 基于 Playwright 浏览器自动化，支持小红书等 yt-dlp 不支持的平台.

通过启动无头 Edge 浏览器，自动：
1. 导航到目标页面
2. 等待 JS 渲染完成
3. 提取视频直链（从 DOM 或网络请求中嗅探）
4. 下载视频文件
5. 提取页面元数据（标题、作者、描述）
6. 截取关键截图用于后续帧分析

用途：
    python -m vk_cli.universal_extractor extract --url https://www.xiaohongshu.com/...
"""

import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime, timezone, timedelta

import requests

from .config import DOWNLOADS_DIR, FRAMES_DIR, EXTRACTED_DIR

CST = timezone(timedelta(hours=8))

# ── 平台检测 ──────────────────────────────────────────────

UNIVERSAL_PLATFORMS = {
    "xiaohongshu": {
        "domains": ["xiaohongshu.com", "xhslink.com"],
        "name": "小红书",
        "needs_js": True,
    },
    "douyin": {
        "domains": ["douyin.com", "iesdouyin.com"],
        "name": "抖音",
        "needs_js": True,
    },
    "weibo": {
        "domains": ["weibo.com", "weibocdn.com"],
        "name": "微博",
        "needs_js": True,
    },
    "kuaishou": {
        "domains": ["kuaishou.com", "chenzhongtech.com"],
        "name": "快手",
        "needs_js": True,
    },
}

def detect_universal_platform(url: str) -> str | None:
    """检测 URL 是否需要浏览器自动化提取."""
    u = url.lower()
    for platform_id, info in UNIVERSAL_PLATFORMS.items():
        for domain in info["domains"]:
            if domain in u:
                return platform_id
    return None


def needs_browser_extraction(url: str) -> bool:
    """判断 URL 是否需要浏览器自动化（yt-dlp 不支持）."""
    return detect_universal_platform(url) is not None


# ── Playwright 浏览器管理 ─────────────────────────────────

_playwright_instance = None
_browser_instance = None

def _get_browser():
    """获取或创建单例 Playwright 浏览器实例（系统 Edge 无头模式）."""
    global _playwright_instance, _browser_instance
    if _browser_instance is None:
        from playwright.sync_api import sync_playwright
        _playwright_instance = sync_playwright().start()
        _browser_instance = _playwright_instance.chromium.launch(
            channel="msedge",
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--proxy-server='direct://'",
                "--no-proxy-server",
            ],
        )
    return _browser_instance


def _close_browser():
    """关闭浏览器实例."""
    global _playwright_instance, _browser_instance
    try:
        if _browser_instance:
            _browser_instance.close()
    except Exception:
        pass
    try:
        if _playwright_instance:
            _playwright_instance.stop()
    except Exception:
        pass
    _browser_instance = None
    _playwright_instance = None


# ── 通用页面提取 ──────────────────────────────────────────

def extract_page_info(url: str, platform: str = None, timeout: int = 30000) -> dict:
    """用浏览器打开页面，提取元数据 + 视频/媒体 URL.

    Returns:
        {
            title: str,
            author: str,
            description: str,
            video_url: str | None,    # 视频直链
            audio_url: str | None,
            images: list[str],         # 页面截图路径
            text_content: str,
            platform: str,
        }
    """
    browser = _get_browser()
    page = browser.new_page(
        viewport={"width": 1920, "height": 1080},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
        ),
    )

    # 收集网络请求中的媒体 URL
    media_urls = []
    def _on_request(request):
        url_lower = request.url.lower()
        if any(ext in url_lower for ext in [".mp4", ".m3u8", ".m4a", ".mp3", ".flv"]):
            media_urls.append(request.url)
        # 也检查 content-type
        ct = request.headers.get("content-type", "")
        if "video/" in ct or "audio/" in ct:
            media_urls.append(request.url)

    page.on("request", _on_request)

    try:
        print(f"  🌐 浏览器打开: {url[:80]}...")
        page.goto(url, wait_until="domcontentloaded", timeout=timeout)

        # 等待页面稳定（JS 渲染）
        time.sleep(3)
        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass  # 有些页面持续轮询，不强求

        # 再等一会儿让视频元素加载
        time.sleep(2)

        # ── 提取元数据 ──
        title = page.title() or ""
        # 尝试从 og:title 获取更准确的标题
        try:
            og_title = page.evaluate(
                """() => {
                    const el = document.querySelector('meta[property="og:title"]');
                    return el ? el.content : '';
                }"""
            )
            if og_title and og_title != title:
                title = og_title
        except Exception:
            pass

        # 描述
        description = ""
        try:
            description = page.evaluate(
                """() => {
                    const el = document.querySelector('meta[property="og:description"]') ||
                               document.querySelector('meta[name="description"]');
                    return el ? el.content : '';
                }"""
            )
        except Exception:
            pass

        # 作者
        author = "未知"
        try:
            author = page.evaluate(
                """() => {
                    const el = document.querySelector('meta[name="author"]');
                    return el ? el.content : '未知';
                }"""
            )
        except Exception:
            pass

        # 页面可见文本内容
        text_content = ""
        try:
            text_content = page.evaluate(
                """() => {
                    return document.body ? document.body.innerText || '' : '';
                }"""
            )[:5000]
        except Exception:
            pass

        # ── 从 DOM 查找视频元素 ──
        video_url = None
        try:
            video_url = page.evaluate(
                """() => {
                    const v = document.querySelector('video');
                    if (v && v.src) return v.src;
                    if (v && v.currentSrc) return v.currentSrc;
                    const sources = document.querySelectorAll('video source');
                    for (const s of sources) {
                        if (s.src) return s.src;
                    }
                    return null;
                }"""
            )
        except Exception:
            pass

        # 如果 DOM 中没有，从网络请求中取最可能的
        if not video_url and media_urls:
            # 优先 mp4，其次 m3u8
            mp4s = [u for u in media_urls if '.mp4' in u.lower()]
            if mp4s:
                video_url = mp4s[0]
            else:
                video_url = media_urls[0]

        print(f"  📹 视频直链: {video_url[:100] if video_url else '未找到'}")

        return {
            "title": title or url[:60],
            "author": author,
            "description": description,
            "video_url": video_url,
            "audio_url": None,
            "text_content": text_content,
            "platform": platform or "unknown",
            "url": url,
        }

    except Exception as e:
        print(f"  ⚠ 页面提取异常: {e}")
        return {
            "title": url[:60],
            "author": "未知",
            "description": "",
            "video_url": None,
            "audio_url": None,
            "text_content": "",
            "platform": platform or "unknown",
            "url": url,
            "error": str(e),
        }
    finally:
        page.close()


def capture_screenshots(url: str, video_id: str, count: int = 5) -> list[Path]:
    """在浏览器中截取页面截图用作关键帧分析."""
    frames_subdir = FRAMES_DIR / video_id
    frames_subdir.mkdir(parents=True, exist_ok=True)

    browser = _get_browser()
    page = browser.new_page(
        viewport={"width": 1920, "height": 1080},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
        ),
    )

    screenshots = []
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        time.sleep(5)  # 等视频加载

        for i in range(count):
            # 如果有视频，快进
            if i > 0:
                try:
                    page.evaluate(
                        f"""() => {{
                            const v = document.querySelector('video');
                            if (v) {{
                                v.currentTime = v.duration * {i / count};
                            }}
                        }}"""
                    )
                    time.sleep(1)
                except Exception:
                    pass

            filepath = frames_subdir / f"{video_id}_{i:06d}.jpg"
            page.screenshot(path=str(filepath), type="jpeg", quality=80)
            screenshots.append(filepath)

        print(f"  📸 截图 {len(screenshots)} 张 → {frames_subdir.name}/")
        return screenshots
    except Exception as e:
        print(f"  ⚠ 截图失败: {e}")
        return screenshots
    finally:
        page.close()


# ── 视频下载 ──────────────────────────────────────────────

def download_video_direct(video_url: str, video_id: str) -> Path | None:
    """直接 HTTP 下载视频文件."""
    if not video_url:
        return None

    output = DOWNLOADS_DIR / f"{video_id}.mp4"
    if output.exists():
        print(f"  📦 视频已存在: {output.name}")
        return output

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Referer": video_url,
    }

    try:
        print(f"  📥 下载视频: {video_url[:80]}...")
        resp = requests.get(video_url, headers=headers, stream=True, timeout=600)
        resp.raise_for_status()

        total = int(resp.headers.get("content-length", 0))
        downloaded = 0
        with open(output, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
                downloaded += len(chunk)
                if total > 0 and downloaded % (5 * 1024 * 1024) == 0:
                    pct = downloaded * 100 // total
                    print(f"    ... {pct}% ({downloaded // 1024 // 1024}MB)")

        size_mb = output.stat().st_size / (1024 * 1024)
        print(f"  ✅ 下载完成: {output.name} ({size_mb:.1f} MB)")
        return output
    except Exception as e:
        print(f"  ⚠ 直接下载失败: {e}")
        if output.exists() and output.stat().st_size < 1024:
            output.unlink()
        return None


def download_with_ytdlp(url: str, video_id: str) -> dict:
    """尝试用 yt-dlp 下载（作为后备方案）."""
    from .downloader import download_video as ytdlp_download
    try:
        return ytdlp_download(url, video_id)
    except Exception as e:
        return {"error": str(e)}


# ── 主入口 ────────────────────────────────────────────────

def extract_universal(url: str, video_id: str = None) -> dict:
    """对任意 URL 执行完整提取流程。

    流程：
    1. 检测平台
    2. 用浏览器打开页面，提取元数据 + 视频直链
    3. 下载视频
    4. 截取页面截图
    5. 保存结构化知识 JSON
    6. 关闭浏览器

    Returns:
        与 downloader.download_video() 兼容的 dict:
        {video_path, audio_path, title, duration_seconds, ...}
    """
    platform = detect_universal_platform(url)
    if not video_id:
        from .config import resolve_video_id
        video_id = resolve_video_id(url)

    print(f"\n{'='*60}")
    print(f"  🔍 通用提取: [{platform or '未知平台'}] {url[:60]}")
    print(f"  🆔 Video ID: {video_id}")
    print(f"{'='*60}")

    try:
        # 1. 浏览器提取页面信息
        page_info = extract_page_info(url, platform=platform)

        # 2. 下载视频
        video_path = None
        if page_info.get("video_url"):
            video_path = download_video_direct(page_info["video_url"], video_id)

        # 如果页面提取没拿到视频但 yt-dlp 支持，回退
        if not video_path:
            print("  🔄 尝试 yt-dlp 下载...")
            yt_result = download_with_ytdlp(url, video_id)
            if "error" not in yt_result:
                video_path = Path(yt_result.get("video_path", "")) if yt_result.get("video_path") else None

        # 3. 截图（无论是否有视频下载，都截图页面内容）
        try:
            capture_screenshots(url, video_id, count=5)
        except Exception as e:
            print(f"  ⚠ 截图跳过: {e}")

        # 4. 保存元数据知识 JSON（供后续 synthesize 使用）
        knowledge_json = {
            "source": {
                "url": url,
                "platform": platform or "unknown",
                "video_id": video_id,
                "title": page_info.get("title", url[:60]),
                "author": page_info.get("author", "未知"),
                "duration_seconds": 0,
                "description": page_info.get("description", ""),
                "tags": [],
            },
            "knowledge_points": [{
                "id": f"kp_{video_id}_001",
                "title": page_info.get("title", "未知标题"),
                "content": page_info.get("text_content", "")[:2000],
                "keywords": [],
                "source_type": "web_extraction",
                "confidence": 0.5,
                "source_url": url,
            }],
            "raw_transcript": "",
            "quality_note": (
                f"浏览器自动化提取：{page_info.get('platform', 'unknown')} 平台。"
                "内容来自页面 DOM 文本，非口播逐字稿。"
                f"{'已下载视频，可进行 ASR 转写' if video_path else '未获取到视频文件'}。"
            ),
            "extraction_metadata": {
                "extracted_at": datetime.now(CST).isoformat(),
                "method": "browser_automation",
                "extraction_level": "metadata_and_text",
                "language": "zh-CN",
                "has_video": video_path is not None,
            },
        }

        filepath = EXTRACTED_DIR / f"{video_id}_knowledge.json"
        filepath.write_text(
            json.dumps(knowledge_json, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"  📝 知识 JSON → {filepath.name}")

        # 5. 关闭浏览器
        _close_browser()

        return {
            "video_path": str(video_path) if video_path else None,
            "audio_path": None,  # 需要后续 extract_audio_from_video
            "title": page_info.get("title", url[:60]),
            "duration_seconds": 0,
            "platform": platform or "unknown",
            "video_id": video_id,
            "knowledge_file": str(filepath),
        }

    except Exception as e:
        _close_browser()
        return {"error": str(e), "url": url, "platform": platform}


# ── CLI 接口 ──────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("用法: python -m vk_cli.universal_extractor <URL>")
        sys.exit(1)

    result = extract_universal(sys.argv[1])
    print(json.dumps(result, ensure_ascii=False, indent=2))
