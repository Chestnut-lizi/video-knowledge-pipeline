"""视频编辑器 — 多轨合成：OpenCV 帧序列 + 音频 + SRT 字幕."""
import json
import subprocess
from pathlib import Path
from .config import VIDEO_DIR, SCRIPTS_DIR, TRANSCRIPTS_DIR, FRAMES_DIR, DOWNLOADS_DIR


def ffmpeg_available() -> bool:
    """检查 FFmpeg 是否可用."""
    try:
        r = subprocess.run(["ffmpeg", "-version"], capture_output=True)
        return r.returncode == 0
    except FileNotFoundError:
        return False


def assemble_opencv(
    frames_dir: str = None,
    audio_path: str = None,
    srt_path: str = None,
    output_name: str = "preview",
    fps: float = 1.0,
) -> Path | None:
    """使用 OpenCV 从关键帧 + 音频合成预览视频（无需 FFmpeg）。

    输出为无音频的 MP4 帧序列。音频需后续用 FFmpeg 混入。
    """
    try:
        import cv2
    except ImportError:
        print("  ❌ OpenCV 未安装")
        return None

    import numpy as np

    VIDEO_DIR.mkdir(parents=True, exist_ok=True)

    # 收集帧文件
    if frames_dir:
        fd = Path(frames_dir)
    else:
        # 自动找最新的 frames 目录
        frame_dirs = sorted(FRAMES_DIR.glob("*/"))
        if not frame_dirs:
            print("  ❌ 未找到关键帧目录，请先运行 frames")
            return None
        fd = frame_dirs[-1]

    frames = sorted(fd.glob("*.jpg"))
    if not frames:
        print(f"  ❌ {fd} 中无帧文件")
        return None

    print(f"  📸 读取 {len(frames)} 帧...")

    # 使用 imdecode 绕过 OpenCV 中文路径 bug
    def _imread(path):
        return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)

    first = _imread(frames[0])
    if first is None:
        print("  ❌ 无法读取帧")
        return None
    h, w = first.shape[:2]

    output = VIDEO_DIR / f"{output_name}.mp4"
    # 尝试多种编码器，Windows 通常不支持 avc1
    for codec_id, ext in [("mp4v", ".mp4"), ("XVID", ".avi"), ("MJPG", ".avi")]:
        fourcc = cv2.VideoWriter_fourcc(*codec_id)
        test_out = VIDEO_DIR / f"{output_name}{ext}"
        writer = cv2.VideoWriter(str(test_out), fourcc, fps, (w, h))
        if writer.isOpened():
            output = test_out
            break
        writer.release()
    else:
        print("  ❌ 无可用的视频编码器")
        return None

    for fpath in frames:
        img = _imread(fpath)
        if img is not None:
            if img.shape[0] != h or img.shape[1] != w:
                img = cv2.resize(img, (w, h))
            writer.write(img)

    writer.release()
    print(f"  ✅ 预览视频 → {output.name} ({len(frames)} 帧, {fps} fps)")

    # 如果有音频，尝试用 FFmpeg 混入
    if audio_path and Path(audio_path).exists():
        if ffmpeg_available():
            final = _mux_audio_ffmpeg(str(output), audio_path, output_name)
            if final:
                return final
        else:
            print("  ⚠ FFmpeg 未安装，跳过音频混入。视频为无声预览")

    return output


def _mux_audio_ffmpeg(video_path: str, audio_path: str, output_name: str) -> Path | None:
    """用 FFmpeg 将音频混入视频."""
    output = VIDEO_DIR / f"{output_name}_with_audio.mp4"
    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-i", audio_path,
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        str(output),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode == 0 and output.exists():
        print(f"  ✅ 音频混入 → {output.name}")
        return output
    else:
        print(f"  ⚠ 音频混入失败: {r.stderr[-200:]}")
        return Path(video_path)


def assemble(
    audio_path: str = None,
    screen_recording: str = None,
    subtitle_path: str = None,
    bgm_path: str = None,
    output_name: str = "final",
) -> Path | None:
    """多轨视频合成。

    无录屏时自动使用 OpenCV 帧序列 + FFmpeg 混音。
    """
    # 无 screen_recording → OpenCV 帧图 + FFmpeg/OpenCV 音频
    if not screen_recording or not Path(screen_recording).exists():
        if not ffmpeg_available():
            print("  ℹ FFmpeg 未安装，使用 OpenCV 帧序列合成（无声）")
        else:
            print("  ℹ 无录屏文件，使用关键帧 + FFmpeg 混音合成")
        # 自动找音频
        if not audio_path:
            m4a_files = sorted(DOWNLOADS_DIR.glob("*.m4a"))
            if m4a_files:
                audio_path = str(m4a_files[-1])
                print(f"  🔊 自动选择音频: {Path(audio_path).name}")
        return assemble_opencv(
            frames_dir=None,
            audio_path=audio_path,
            srt_path=subtitle_path,
            output_name=output_name,
        )

    # 有录屏 → FFmpeg 全功能合成
    if not ffmpeg_available():
        print("❌ FFmpeg 未安装 → https://ffmpeg.org/download.html")
        return None

    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    output = VIDEO_DIR / f"{output_name}.mp4"

    # 构建滤镜图
    inputs = []
    filter_parts = []

    # 输入 0: 口播录音
    if audio_path and Path(audio_path).exists():
        inputs.extend(["-i", audio_path])
        audio_idx = 0
    else:
        audio_idx = None

    # 输入 1: 电脑录屏
    if screen_recording and Path(screen_recording).exists():
        sr_idx = len(inputs) // 2
        inputs.extend(["-i", screen_recording])
    else:
        sr_idx = None

    # 输入: 背景音乐
    if bgm_path and Path(bgm_path).exists():
        bgm_idx = len(inputs) // 2
        inputs.extend(["-i", bgm_path])
    else:
        bgm_idx = None

    if not inputs:
        print("❌ 没有可用的输入文件")
        return None

    # 音频混合
    if audio_idx is not None and bgm_idx is not None:
        filter_parts.append(
            f"[{audio_idx}:a]volume=1.0[voice];"
            f"[{bgm_idx}:a]volume=0.2[bgm];"
            f"[voice][bgm]amix=inputs=2:duration=first[audio_out]"
        )
        audio_label = "[audio_out]"
    elif audio_idx is not None:
        audio_label = f"{audio_idx}:a"
    else:
        audio_label = None

    video_label = f"{sr_idx}:v" if sr_idx is not None else None

    # 字幕
    if subtitle_path and Path(subtitle_path).exists():
        sub_filter = f"subtitles={subtitle_path}:force_style='FontSize=24,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=1'"
        if video_label:
            filter_parts.append(f"[{video_label}]{sub_filter}[v_out]")
            video_label = "[v_out]"
        else:
            filter_parts.append(
                f"color=c=black:s=1920x1080:d=9999[bg];"
                f"[bg]{sub_filter}[v_out]"
            )
            video_label = "[v_out]"

    filter_str = ";".join(filter_parts) if filter_parts else None

    cmd = ["ffmpeg", "-y"] + inputs
    if filter_str:
        cmd.extend(["-filter_complex", filter_str])
    if video_label:
        cmd.extend(["-map", video_label])
    if audio_label:
        cmd.extend(["-map", audio_label])
    cmd.extend([
        "-c:v", "libx264", "-preset", "medium", "-crf", "23",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        str(output),
    ])

    print(f"  🎬 合成中 → {output.name}...")
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode == 0 and output.exists():
        print(f"  ✅ → {output.name}")
        return output
    else:
        print(f"  ❌ 合成失败: {r.stderr[-500:]}")
        return None


def burn_subtitles(
    video_path: str,
    subtitle_path: str,
    output_name: str = None,
) -> Path | None:
    """将 SRT 字幕烧录到视频中."""
    vp = Path(video_path)
    if not vp.exists():
        return None
    output_name = output_name or f"{vp.stem}_subtitled"
    output = vp.parent / f"{output_name}.mp4"
    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-vf", f"subtitles={subtitle_path}:force_style='FontSize=22,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000'",
        "-c:v", "libx264", "-crf", "20",
        "-c:a", "copy",
        str(output),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode == 0:
        print(f"  ✅ 字幕烧录 → {output.name}")
        return output
    return None
