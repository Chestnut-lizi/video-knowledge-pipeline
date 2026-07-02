"""知识解析器 — LLM 从逐字稿 + 画面分析中提取结构化知识."""
import json
from pathlib import Path
from .config import EXTRACTED_DIR, TRANSCRIPTS_DIR, FRAMES_DIR


PARSE_SYSTEM_PROMPT = """你是一位知识提取专家。请从视频逐字稿和画面分析中提取结构化的知识点。

## 输出格式（严格 JSON）
{
  "knowledge_points": [
    {
      "id": "kp_001",
      "timestamp_start": 12.5,
      "timestamp_end": 45.3,
      "title": "知识点标题",
      "category": "基础操作|进阶功能|高级技巧",
      "content": "详细讲解内容（保留原文细节，不要概括丢失信息）",
      "key_operations": ["操作步骤1", "操作步骤2"],
      "code_snippets": [],
      "screen_actions": ["点击XX按钮", "输入XX命令"],
      "concepts_defined": ["术语1：定义"],
      "confidence": 0.9
    }
  ],
  "topic_summary": "本视频核心主题的一句话概述",
  "difficulty_level": "beginner|intermediate|advanced"
}

## 要求
1. 每个知识点必须有明确的时间戳范围
2. content 字段保留原文细节，不要过度概括
3. 识别屏幕操作步骤（点击、输入、拖拽等）
4. 提取代码片段和命令
5. 标注难度等级和可信度"""


def parse_transcript(
    transcript_path: str,
    frame_analysis_path: str = None,
    api_key: str = None,
    api_base: str = None,
    model: str = None,
) -> dict:
    """从逐字稿 + 画面分析提取结构化知识。

    Args:
        transcript_path: 逐字稿 JSON 路径
        frame_analysis_path: 画面分析 JSON 路径（可选）
    """
    from .config import LLM_API_KEY, LLM_API_BASE, LLM_MODEL
    api_key = api_key or LLM_API_KEY
    api_base = api_base or LLM_API_BASE
    model = model or LLM_MODEL

    if not api_key:
        raise ValueError("请设置 LLM_API_KEY")

    # 加载逐字稿
    transcript_file = Path(transcript_path)
    if not transcript_file.exists():
        transcript_file = TRANSCRIPTS_DIR / transcript_path
    transcript_data = json.loads(transcript_file.read_text(encoding="utf-8"))
    video_id = transcript_data.get("video_id", transcript_file.stem.replace("_transcript", ""))
    segments = transcript_data.get("segments", [])
    full_text = transcript_data.get("full_text", "")

    # 加载画面分析
    frame_context = ""
    if frame_analysis_path:
        fa_path = Path(frame_analysis_path)
        if not fa_path.exists():
            fa_path = FRAMES_DIR / frame_analysis_path
        if fa_path.exists():
            fa_data = json.loads(fa_path.read_text(encoding="utf-8"))
            frame_context = fa_data.get("full_analysis", "")[:8000]

    # 构建带时间戳的逐字稿输入
    transcript_with_ts = []
    for seg in segments:
        transcript_with_ts.append(
            f"[{seg['start']:.1f}s-{seg['end']:.1f}s] {seg['text']}"
        )
    transcript_text = "\n".join(transcript_with_ts)

    # 如果太长，分段处理
    max_chars = 15000
    all_kps = []
    topic_summaries = []

    chunks = _split_transcript(segments, max_chars)
    total_chunks = len(chunks)

    from openai import OpenAI
    client = OpenAI(api_key=api_key, base_url=api_base)

    for ci, chunk_segments in enumerate(chunks):
        chunk_text = "\n".join(
            f"[{s['start']:.1f}s-{s['end']:.1f}s] {s['text']}"
            for s in chunk_segments
        )

        user_prompt = f"""请从以下视频逐字稿中提取知识点：

## 逐字稿（含时间戳）
{chunk_text}

## 画面参考
{frame_context if frame_context else "（无画面数据）"}

请输出 JSON 格式的知识点列表。只输出 JSON，不要其他内容。"""

        print(f"  🤖 解析第 {ci+1}/{total_chunks} 段...")
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": PARSE_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=4000,
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            raw = response.choices[0].message.content

            # 清理可能的 markdown 包裹
            raw = raw.strip()
            if raw.startswith("```"):
                raw = raw.split("\n", 1)[1]
                if raw.endswith("```"):
                    raw = raw[:-3]

            parsed = json.loads(raw)
            kps = parsed.get("knowledge_points", [])
            # 重新编号，避免重复
            for i, kp in enumerate(kps):
                kp["id"] = f"kp_{video_id}_{ci:02d}_{i+1:03d}"
            all_kps.extend(kps)

            if parsed.get("topic_summary"):
                topic_summaries.append(parsed["topic_summary"])

        except json.JSONDecodeError as e:
            print(f"    ⚠ JSON 解析失败: {e}, 原始: {raw[:200]}")
        except Exception as e:
            print(f"    ⚠ 解析失败: {e}")

    result = {
        "source_type": "transcription",
        "video_id": video_id,
        "topic_summary": "; ".join(topic_summaries) if topic_summaries else "",
        "knowledge_points": all_kps,
        "extraction_metadata": {
            "method": "llm_parse",
            "extraction_level": "transcription",
            "segment_count": len(segments),
            "total_duration": transcript_data.get("duration_seconds", 0),
        },
    }

    # 保存
    output_path = EXTRACTED_DIR / f"{video_id}_parsed_knowledge.json"
    output_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"  ✅ 知识解析 → {output_path.name}  ({len(all_kps)} 个知识点)")

    return result


def _split_transcript(segments: list, max_chars: int) -> list[list]:
    """将逐字稿按字符数分块，尽量在句子边界分割."""
    chunks = []
    current = []
    current_len = 0

    for seg in segments:
        seg_text = f"[{seg['start']:.1f}s-{seg['end']:.1f}s] {seg['text']}"
        seg_len = len(seg_text)

        if current_len + seg_len > max_chars and current:
            chunks.append(current)
            current = []
            current_len = 0

        current.append(seg)
        current_len += seg_len

    if current:
        chunks.append(current)

    return chunks
