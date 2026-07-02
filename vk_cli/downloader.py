"""视频下载器 — 使用 yt-dlp 下载 B站/YouTube 等平台视频和音频。

对于 yt-dlp 不支持的平台（小红书、抖音等），自动回退到浏览器自动化提取。
"""
import hashlib
import subprocess
import sys
from pathlib import Path
from .config import DOWNLOADS_DIR, resolve_video_id


def _yt_dlp(args: list, timeout: int = 600) -> subprocess.CompletedProcess:
    """调用 yt-dlp，兼容不直接在 PATH 中的情况。自动注入反爬 headers."""
    base_args = [
        sys.executable, "-m", "yt_dlp",
        "--force-ipv4",
        "--no-check-certificates",
        "--extractor-retries", "3",
        "--add-header", "User-Agent:Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "--add-header", "Referer:https://www.bilibili.com/",
        "--add-header", "Origin:https://www.bilibili.com",
    ]
    cmd = base_args + args
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def download_video(url: str, video_id: str) -> dict:
    """下载视频文件，返回 {video_path, audio_path, title, duration}."""
    outtmpl = str(DOWNLOADS_DIR / f"{video_id}.%(ext)s")
    audio_out = str(DOWNLOADS_DIR / f"{video_id}_audio.%(ext)s")

    try:
        # 先获取元信息
        info_result = _yt_dlp(["--dump-json", "--no-playlist", url])
        if info_result.returncode != 0:
            return {"error": f"获取视频信息失败: {info_result.stderr}"}

        import json
        info = json.loads(info_result.stdout)
        title = info.get("title", "未知标题")
        duration = info.get("duration", 0)

        # 下载音频
        _yt_dlp([
            "--no-playlist",
            "-f", "bestaudio",
            "--extract-audio", "--audio-format", "mp3",
            "-o", audio_out,
            url,
        ])
        audio_path = None
        for f in DOWNLOADS_DIR.glob(f"{video_id}_audio.*"):
            audio_path = f
            break

        # 下载视频
        _yt_dlp([
            "--no-playlist",
            "-f", "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
            "--merge-output-format", "mp4",
            "-o", outtmpl,
            url,
        ])
        video_path = None
        for f in DOWNLOADS_DIR.glob(f"{video_id}.mp4"):
            if "_audio" not in f.name:
                video_path = f
                break

        return {
            "video_path": str(video_path) if video_path else None,
            "audio_path": str(audio_path) if audio_path else None,
            "title": title,
            "duration_seconds": duration,
        }
    except subprocess.TimeoutExpired:
        return {"error": "下载超时"}
    except Exception as e:
        return {"error": str(e)}


def download_audio_only(url: str, video_id: str) -> dict:
    """仅下载音频（用于快速 ASR 转写），返回 {audio_path, title, duration}."""
    audio_out = str(DOWNLOADS_DIR / f"{video_id}_audio.%(ext)s")

    try:
        info_result = _yt_dlp(["--dump-json", "--no-playlist", url])
        if info_result.returncode != 0:
            return {"error": f"获取视频信息失败: {info_result.stderr}"}

        import json
        info = json.loads(info_result.stdout)

        _yt_dlp([
            "--no-playlist",
            "-f", "bestaudio",
            "--extract-audio", "--audio-format", "mp3",
            "-o", audio_out,
            url,
        ])

        audio_path = None
        for f in DOWNLOADS_DIR.glob(f"{video_id}_audio.*"):
            audio_path = f
            break

        return {
            "audio_path": str(audio_path) if audio_path else None,
            "title": info.get("title", "未知标题"),
            "duration_seconds": info.get("duration", 0),
        }
    except subprocess.TimeoutExpired:
        return {"error": "下载超时"}
    except Exception as e:
        return {"error": str(e)}


def extract_audio_from_video(video_path: str, output_name: str) -> str | None:
    """从已有视频提取音频."""
    out = DOWNLOADS_DIR / f"{output_name}.mp3"
    cmd = [
        "ffmpeg", "-y", "-i", video_path,
        "-vn", "-acodec", "libmp3lame", "-q:a", "2",
        str(out),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode == 0 and out.exists():
        return str(out)
    return None


def download_universal(url: str, video_id: str = None) -> dict:
    """通用下载入口：yt-dlp 优先，浏览器自动化回退。

    对任意视频链接下载视频+音频：
    1. 先尝试 yt-dlp（支持 1000+ 平台）
    2. 若失败，检测是否浏览器自动化平台（小红书等）
    3. 使用 Playwright 浏览器提取并下载

    Returns:
        {video_path, audio_path, title, duration_seconds, platform, method}
    """
    if not video_id:
        video_id = resolve_video_id(url)

    # 先尝试 yt-dlp
    print(f"  🔽 尝试 yt-dlp 下载: {url[:60]}...")
    result = download_video(url, video_id)
    if "error" not in result and result.get("video_path"):
        result["method"] = "yt-dlp"
        result["platform"] = "auto"
        return result

    # yt-dlp 失败，检查是否需要浏览器自动化
    from .universal_extractor import needs_browser_extraction, detect_universal_platform

    platform = detect_universal_platform(url)
    if not platform:
        # 也不是浏览器平台，返回 yt-dlp 的错误
        result["method"] = "yt-dlp"
        return result

    print(f"  🔄 yt-dlp 不支持 {platform}，切换到浏览器自动化...")

    try:
        from .universal_extractor import extract_universal
        browser_result = extract_universal(url, video_id)
        if "error" not in browser_result:
            # 如果有视频但没有音频，尝试从视频提取音频
            audio_path = browser_result.get("audio_path")
            video_path = browser_result.get("video_path")
            if video_path and not audio_path:
                try:
                    audio_path = extract_audio_from_video(video_path, f"{video_id}_audio")
                except Exception:
                    pass
            return {
                "video_path": video_path,
                "audio_path": audio_path,
                "title": browser_result.get("title", url[:60]),
                "duration_seconds": browser_result.get("duration_seconds", 0),
                "method": "browser",
                "platform": platform,
            }
        return {"error": browser_result.get("error", "浏览器提取失败"), **browser_result}
    except ImportError:
        print(f"  ⚠ Playwright 未安装，无法提取 {platform}")
    except Exception as e:
        print(f"  ⚠ 浏览器提取异常: {e}")

    return {"error": f"所有下载方式均失败: yt-dlp不支持{platform}，浏览器提取不可用"}
