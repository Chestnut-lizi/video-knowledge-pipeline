"""画面帧分析 — 抽取关键帧 + OCR 识别屏幕文字 + 画面描述."""
import json
import subprocess
from pathlib import Path
from .config import FRAMES_DIR, DOWNLOADS_DIR


def extract_keyframes_opencv(video_path: str, video_id: str, interval: float = 3.0) -> list[Path]:
    """使用 OpenCV 从视频中每隔 interval 秒抽取一帧，返回帧文件路径列表。

    优先使用 OpenCV（无需 FFmpeg），失败时回退到 FFmpeg。
    """
    frames_subdir = FRAMES_DIR / video_id
    frames_subdir.mkdir(parents=True, exist_ok=True)

    try:
        import cv2
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise RuntimeError(f"无法打开视频: {video_path}")

        fps = cap.get(cv2.CAP_PROP_FPS)
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if fps <= 0:
            fps = 30.0

        frame_interval = int(fps * interval)
        if frame_interval < 1:
            frame_interval = 1

        frames = []
        frame_idx = 0
        saved_count = 0

        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx % frame_interval == 0:
                out_path = frames_subdir / f"{video_id}_{saved_count:06d}.jpg"
                ok = cv2.imwrite(str(out_path), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if not ok:
                    raise RuntimeError(f"OpenCV imwrite 失败（路径含中文？）: {out_path}")
                frames.append(out_path)
                saved_count += 1

            frame_idx += 1

        cap.release()
        print(f"  🖼 OpenCV 抽取 {len(frames)} 关键帧 (间隔 {interval}s, fps={fps:.0f})")
        return frames

    except ImportError:
        print("  ⚠ OpenCV 不可用，尝试 FFmpeg...")
        return _extract_keyframes_ffmpeg(video_path, video_id, interval)
    except Exception as e:
        print(f"  ⚠ OpenCV 抽帧失败: {e}，尝试 FFmpeg...")
        return _extract_keyframes_ffmpeg(video_path, video_id, interval)


def _extract_keyframes_ffmpeg(video_path: str, video_id: str, interval: float = 3.0) -> list[Path]:
    """FFmpeg 回退方案."""
    frames_subdir = FRAMES_DIR / video_id
    frames_subdir.mkdir(parents=True, exist_ok=True)
    out_pattern = str(frames_subdir / f"{video_id}_%06d.jpg")
    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-vf", f"fps=1/{interval}",
        "-q:v", "3",
        out_pattern,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        print(f"  ⚠ FFmpeg 抽帧也失败: {r.stderr[-200:]}")
        return []
    frames = sorted(frames_subdir.glob(f"{video_id}_*.jpg"))
    print(f"  🖼 FFmpeg 抽取 {len(frames)} 关键帧 (间隔 {interval}s)")
    return frames


def extract_keyframes(video_path: str, video_id: str, interval: float = 3.0) -> list[Path]:
    """从视频中抽取关键帧（OpenCV 优先，FFmpeg 回退）."""
    return extract_keyframes_opencv(video_path, video_id, interval)


def analyze_frames_with_llm(
    frames: list[Path],
    video_id: str,
    api_key: str = None,
    api_base: str = None,
    model: str = None,
) -> dict:
    """使用多模态 LLM 分析关键帧画面内容（OCR + 操作步骤识别）。

    将帧按时间分组（每 30 秒一组），批量发送给 LLM 分析：
    - 屏幕上显示的文字内容（OCR）
    - 当前正在进行的操作步骤
    - 界面变化描述

    Returns:
        {
            frame_analyses: [
                {timestamp_range: "00:00 - 00:30", frames: [...], content: "..."},
                ...
            ],
            full_analysis: str,
        }
    """
    from .config import LLM_API_KEY, LLM_API_BASE, LLM_MODEL
    api_key = api_key or LLM_API_KEY
    api_base = api_base or LLM_API_BASE
    model = model or LLM_MODEL

    if not frames:
        return {"frame_analyses": [], "full_analysis": ""}

    if not api_key:
        print("  ⚠ 无 LLM API Key，跳过画面内容分析。帧文件已保存到 frames/ 目录")
        return {
            "frame_analyses": [],
            "full_analysis": "",
            "frames_dir": str(FRAMES_DIR / video_id),
            "frame_count": len(frames),
        }

    from openai import OpenAI
    import base64

    client = OpenAI(api_key=api_key, base_url=api_base)

    # 分组：每 10 帧一组（约 30 秒内容）
    group_size = 10
    analyses = []
    all_descriptions = []

    for group_idx in range(0, len(frames), group_size):
        group = frames[group_idx:group_idx + group_size]
        if not group:
            continue

        start_time = group_idx * 3  # 3s interval
        end_time = start_time + len(group) * 3
        ts_range = f"{int(start_time//60):02d}:{int(start_time%60):02d} - {int(end_time//60):02d}:{int(end_time%60):02d}"

        # 选首尾各 1 张 + 中间 2 张（共 4 张）
        sample_indices = [0]
        if len(group) > 2:
            sample_indices.append(len(group) // 3)
            sample_indices.append(2 * len(group) // 3)
        if len(group) > 1:
            sample_indices.append(len(group) - 1)
        sample_indices = sorted(set(sample_indices))

        content_parts = []
        for si in sample_indices:
            fp = group[si]
            try:
                b64 = base64.b64encode(fp.read_bytes()).decode()
                content_parts.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                })
            except Exception:
                pass

        if not content_parts:
            continue

        prompt = f"""请分析这段视频画面（时间 {ts_range}）：

1. 屏幕上显示的文字内容（逐行 OCR）
2. 当前演示的操作步骤
3. 界面/窗口的变化

请用中文简要描述。"""

        try:
            response = client.chat.completions.create(
                model=model,
                messages=[{
                    "role": "user",
                    "content": [{"type": "text", "text": prompt}] + content_parts,
                }],
                max_tokens=2000,
                temperature=0.1,
            )
            desc = response.choices[0].message.content.strip()
        except Exception as e:
            desc = f"(分析失败: {e})"

        analyses.append({
            "timestamp_range": ts_range,
            "frame_count": len(group),
            "content": desc,
        })
        all_descriptions.append(f"## {ts_range}\n{desc}")

    full = "\n\n".join(all_descriptions)

    # 保存
    output_path = FRAMES_DIR / video_id / f"{video_id}_frame_analysis.json"
    output_data = {
        "video_id": video_id,
        "frame_analyses": analyses,
        "full_analysis": full,
    }
    output_path.write_text(
        json.dumps(output_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"  📊 画面分析 → {output_path.name}  ({len(analyses)} 组)")

    return output_data
