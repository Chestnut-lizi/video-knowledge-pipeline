"""ASR 语音转写 — 支持本地 faster-whisper + 硅基流动云端 API."""
import json
import re
from pathlib import Path
from datetime import timedelta

from .config import (
    TRANSCRIPTS_DIR, WHISPER_MODEL, WHISPER_LANGUAGE,
    ASR_PROVIDER, ASR_CLOUD_MODEL, ASR_CLOUD_API_BASE,
    LLM_API_KEY,
)


def format_timestamp(seconds: float) -> str:
    """秒数 → SRT/ASS 格式时间戳: HH:MM:SS,mmm."""
    td = timedelta(seconds=seconds)
    total_sec = int(td.total_seconds())
    h = total_sec // 3600
    m = (total_sec % 3600) // 60
    s = total_sec % 60
    ms = int((seconds - int(seconds)) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _transcribe_local(audio_path: str, model_size: str, language) -> tuple:
    """本地 faster-whisper 转写，返回 (segments, info)."""
    from faster_whisper import WhisperModel

    print(f"  🎙 加载本地 Whisper 模型: {model_size}...")
    model = WhisperModel(model_size, device="cpu", compute_type="int8", local_files_only=True)

    print(f"  📝 转写中...")
    segments_result, info = model.transcribe(
        audio_path,
        language=language,
        beam_size=5,
        vad_filter=True,
        condition_on_previous_text=False,
        initial_prompt="这是一段关于Agent Skills、AI技术教程的中文视频，包含英文技术术语。",
    )
    return segments_result, info


def _transcribe_cloud(audio_path: str) -> dict:
    """硅基流动云端 ASR 转写，返回 {text, language, duration}."""
    import requests

    api_key = LLM_API_KEY
    if not api_key:
        raise ValueError("云端 ASR 需要 LLM_API_KEY（共用硅基流动 API Key）")

    file_size_mb = Path(audio_path).stat().st_size / 1e6
    print(f"  ☁️  调用云端 ASR: {ASR_CLOUD_MODEL} (音频 {file_size_mb:.1f}MB)...")

    url = f"{ASR_CLOUD_API_BASE}/audio/transcriptions"
    headers = {"Authorization": f"Bearer {api_key}"}

    # 获取音频时长
    import subprocess
    dur = 0
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", audio_path],
            capture_output=True, text=True
        )
        dur = float(r.stdout.strip())
    except Exception:
        pass

    with open(audio_path, "rb") as f:
        files = {
            "file": ("audio.mp3", f, "audio/mpeg"),
            "model": (None, ASR_CLOUD_MODEL),
        }
        r = requests.post(url, headers=headers, files=files, timeout=300)

    if r.status_code != 200:
        raise RuntimeError(f"云端 ASR 失败 (HTTP {r.status_code}): {r.text[:300]}")

    data = r.json()
    full_text = data.get("text", "")

    # 云端 API 不返时间戳，按句子粗略分段
    segments = _split_text_to_segments(full_text, dur)

    return {
        "full_text": full_text,
        "segments": segments,
        "language": "zh",
        "duration_seconds": dur,
    }


def _split_text_to_segments(full_text: str, total_duration: float) -> list[dict]:
    """将纯文本按句子/自然断点分成伪分段，均匀分配时间戳。"""
    # 按中文/英文标点分割
    chunks = re.split(r'([。！？；：\.!?;:\n]+)', full_text)

    # 合并分隔符到前一个 chunk
    merged = []
    i = 0
    while i < len(chunks):
        text_part = chunks[i].strip()
        sep = chunks[i + 1] if i + 1 < len(chunks) else ""
        if text_part:
            merged.append(text_part + sep)
            i += 2 if sep and re.match(r'[。！？\\.!?\n]', sep) else 1
        else:
            i += 1

    # 过滤太短的段
    merged = [m.strip() for m in merged if len(m.strip()) >= 2]

    if not merged:
        return [{"id": 1, "start": 0, "end": total_duration, "text": full_text}]

    # 按字符数比例分配时间
    total_chars = sum(len(m) for m in merged)
    segments = []
    current_time = 0.0

    for idx, text in enumerate(merged):
        char_ratio = len(text) / total_chars if total_chars > 0 else 1 / len(merged)
        seg_duration = total_duration * char_ratio
        segments.append({
            "id": idx + 1,
            "start": round(current_time, 3),
            "end": round(current_time + seg_duration, 3),
            "text": text,
        })
        current_time += seg_duration

    # 修正最后一段的结束时间
    if segments:
        segments[-1]["end"] = round(total_duration, 3)

    return segments


def transcribe(
    audio_path: str,
    video_id: str,
    model_size: str = None,
    language: str = None,
) -> dict:
    """对音频文件做 ASR 转写，输出逐字稿 JSON + SRT 字幕。

    根据 ASR_PROVIDER 配置选择本地 or 云端模式。

    Returns:
        {
            transcript_path: str,      # 逐字稿 JSON
            srt_path: str,             # SRT 字幕文件
            segments: list[dict],      # [{start, end, text}]
            full_text: str,            # 完整纯文本
            duration_seconds: float,   # 音频总时长
        }
    """
    model_size = model_size or WHISPER_MODEL
    language = language or WHISPER_LANGUAGE

    if ASR_PROVIDER == "cloud":
        result = _transcribe_cloud(audio_path)
        segments = result["segments"]
        full_text = result["full_text"]
        duration = result["duration_seconds"]
        detected_lang = result.get("language", "zh")
    else:
        segments_result, info = _transcribe_local(audio_path, model_size, language)

        segments = []
        full_lines = []
        idx = 0
        for seg in segments_result:
            idx += 1
            segments.append({
                "id": idx,
                "start": round(seg.start, 3),
                "end": round(seg.end, 3),
                "text": seg.text.strip(),
            })
            full_lines.append(seg.text.strip())

        full_text = "\n".join(full_lines)
        duration = info.duration
        detected_lang = info.language

    # 构建 SRT
    srt_lines = []
    for seg in segments:
        idx = seg["id"]
        start_ts = format_timestamp(seg["start"])
        end_ts = format_timestamp(seg["end"])
        srt_lines.append(f"{idx}")
        srt_lines.append(f"{start_ts} --> {end_ts}")
        srt_lines.append(seg["text"])
        srt_lines.append("")

    # 保存逐字稿 JSON
    transcript_data = {
        "video_id": video_id,
        "language": detected_lang,
        "duration_seconds": round(duration, 1),
        "segments": segments,
        "full_text": full_text,
        "asr_provider": ASR_PROVIDER,
    }
    json_path = TRANSCRIPTS_DIR / f"{video_id}_transcript.json"
    json_path.write_text(
        json.dumps(transcript_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # 保存 SRT
    srt_path = TRANSCRIPTS_DIR / f"{video_id}_subtitle.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    provider_label = "云端" if ASR_PROVIDER == "cloud" else "本地"
    print(f"  ✅ 逐字稿 → {json_path.name}  ({len(segments)} 段, {duration:.0f}s, {provider_label})")
    print(f"  ✅ 字幕   → {srt_path.name}")

    return {
        "transcript_path": str(json_path),
        "srt_path": str(srt_path),
        "segments": segments,
        "full_text": full_text,
        "duration_seconds": round(duration, 1),
    }
