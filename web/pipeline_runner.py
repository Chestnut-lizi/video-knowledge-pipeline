"""
Pipeline Runner — 将 8 步视频知识流水线封装为带回调的异步编排器。
供 FastAPI SSE 端点调用，每步完成后推送进度事件。
"""
import asyncio
import json
import os
import re as _re
import sys
import traceback
from pathlib import Path
from typing import Callable, Awaitable

# 确保项目根目录在 sys.path（web/ 的父目录）
PROJECT_ROOT = Path(__file__).parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from vk_cli.config import (
    resolve_video_id, DOWNLOADS_DIR, TRANSCRIPTS_DIR,
    FRAMES_DIR, EXTRACTED_DIR, OUTPUT_DIR,
)

StepCallback = Callable[[str, str, str], Awaitable[None]]
"""on_step(step_name, status, detail)"""

STEPS = [
    ("download",    "视频下载"),
    ("transcribe",  "ASR 转写"),
    ("frames",      "关键帧提取"),
    ("parse",       "知识解析"),
    ("extract",     "元数据提取"),
    ("synthesize",  "知识融合"),
    ("script",      "脚本生成"),
    ("edit",        "视频预览"),
]


def _content_length(filepath) -> int:
    try:
        return len(Path(filepath).read_text(encoding="utf-8"))
    except Exception:
        return 0


# ── 单视频独立输出函数 ──────────────────────────────────

def _build_single_framework(vid: str) -> Path:
    """为单个视频生成知识框架 markdown，不混入其他视频数据。"""
    parsed_file = EXTRACTED_DIR / f"{vid}_parsed_knowledge.json"
    if not parsed_file.exists():
        raise RuntimeError(f"解析结果不存在: {parsed_file.name}")

    data = json.loads(parsed_file.read_text(encoding="utf-8"))
    kps = data.get("knowledge_points", [])
    title = data.get("title", vid)

    out = OUTPUT_DIR / "synthesized" / f"{vid}_knowledge_framework.md"
    out.parent.mkdir(parents=True, exist_ok=True)

    lines = []
    lines.append(f"# {title}")
    lines.append(f"> 视频ID: {vid} | 知识点: {len(kps)} 个")
    lines.append("> 本文件仅包含此视频的知识点，独立于其他任务")
    lines.append("")

    for i, kp in enumerate(kps, 1):
        kp_title = kp.get("title", f"知识点 {i}")
        content = kp.get("content", "")
        ts = kp.get("timestamp_start", 0)
        ts_end = kp.get("timestamp_end", 0)

        lines.append(f"## {i}. {kp_title}")
        lines.append(f"> 时间: {ts:.0f}s - {ts_end:.0f}s")
        lines.append("")
        lines.append(content)
        lines.append("")

        if kp.get("key_points"):
            for pt in kp["key_points"]:
                lines.append(f"- {pt}")
            lines.append("")

        if kp.get("key_operations"):
            lines.append(f"**操作步骤**: {' → '.join(kp['key_operations'])}")
            lines.append("")

    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def _build_single_script(vid: str, framework_path: Path) -> Path:
    """为单个视频生成分镜脚本 markdown。"""
    fw_text = framework_path.read_text(encoding="utf-8")

    # 解析知识条目
    kp_pattern = r'^## \d+\. (.+?)\n> 时间: (\d+?)s - (\d+?)s\n\n(.+?)(?=\n## |$)'
    matches = list(_re.finditer(kp_pattern, fw_text, _re.MULTILINE | _re.DOTALL))

    items = []
    for m in matches:
        items.append({
            "title": m.group(1).strip(),
            "start": float(m.group(2)),
            "end": float(m.group(3)),
            "content": m.group(4).strip(),
        })

    out = OUTPUT_DIR / "scripts" / f"{vid}_shot_script.md"
    out.parent.mkdir(parents=True, exist_ok=True)

    total_dur = sum(max(8, len(it["content"]) // 4) for it in items)
    total_min, total_sec = divmod(total_dur, 60)

    lines = []
    lines.append(f"# 视频分镜脚本")
    lines.append(f"> 视频ID: {vid} | 镜头数: {len(items)} | 预估时长: {total_min}分{total_sec}秒")
    lines.append("> 本脚本仅包含此视频内容，独立于其他任务")
    lines.append("")

    # 分镜表
    lines.append("| 镜头 | 时长(s) | 口播词 | 画面描述 |")
    lines.append("|------|---------|--------|----------|")

    all_vo = []
    for i, item in enumerate(items):
        dur = max(8, len(item["content"]) // 4)
        vo_short = item["content"][:100]
        if len(item["content"]) > 100:
            vo_short += "..."
        screen = f"录屏/图示: {item['title']}"
        lines.append(f"| {i+1} | {dur} | {vo_short} | {screen} |")
        all_vo.append(f"【{i+1}】{item['content']}")

    lines.append("")

    # 完整口播稿
    lines.append("## 完整口播稿")
    lines.append("")
    for vo in all_vo:
        lines.append(vo)
        lines.append("")

    out.write_text("\n".join(lines), encoding="utf-8")

    # 单独口播 txt
    vo_path = OUTPUT_DIR / "scripts" / f"{vid}_voiceover.txt"
    vo_path.write_text("\n\n".join(all_vo), encoding="utf-8")

    return out


async def run_auto_steps(url: str, on_step: StepCallback) -> str | None:
    """运行自动步骤 1-5（下载→转写→帧→解析→提取）。
    完成后返回 vid 供后续手动阶段使用；失败返回 None。"""
    _m = _re.search(r'https?://[^\s]+', url)
    pure_url = _m.group(0).rstrip(';；，,。.') if _m else url
    vid = resolve_video_id(pure_url)

    await on_step("_vid", "done", vid)

    for step_name, label in STEPS[:5]:  # 仅自动步骤 1-5
        await on_step(step_name, "pending", label)

    # ── Step 1: download ──────────────────────────────
    await on_step("download", "running", "检测视频源...")
    try:
        from vk_cli import downloader
        existing = list(DOWNLOADS_DIR.glob(f"{vid}.mp4"))
        if existing:
            await on_step("download", "done", f"已缓存 ({existing[0].name})")
        else:
            result = await asyncio.to_thread(downloader.download_universal, pure_url, vid)
            if "error" in result:
                raise RuntimeError(result["error"])
            vp = result.get("video_path")
            if not vp or not Path(vp).exists():
                raise RuntimeError("下载未产出视频文件")
            title = result.get("title", "")
            dur = result.get("duration_seconds", 0)
            await on_step("download", "done", f"{title[:40]} ({dur:.0f}s)")
    except Exception as e:
        await on_step("download", "failed", str(e)[:100])
        return None

    # ── Step 2: transcribe ────────────────────────────
    await on_step("transcribe", "running", "加载 Whisper...")
    try:
        from vk_cli import transcriber
        af = list(DOWNLOADS_DIR.glob(f"{vid}_audio.*")) + list(DOWNLOADS_DIR.glob(f"{vid}.mp3"))
        if not af:
            vf = list(DOWNLOADS_DIR.glob(f"{vid}.mp4"))
            if vf:
                from vk_cli.downloader import extract_audio_from_video
                audio_path = extract_audio_from_video(str(vf[0]), f"{vid}_audio")
                if not audio_path:
                    raise RuntimeError("音频提取失败")
            else:
                raise RuntimeError("未找到下载文件")
        else:
            audio_path = str(af[0])

        ts_json = TRANSCRIPTS_DIR / f"{vid}_transcript.json"
        if ts_json.exists():
            segs = len(json.loads(ts_json.read_text(encoding="utf-8")).get("segments", []))
            await on_step("transcribe", "done", f"已缓存 ({segs} 段)")
        else:
            await on_step("transcribe", "running", f"转写中...")
            r = await asyncio.to_thread(transcriber.transcribe, audio_path, vid)
            segs = len(r.get("segments", []))
            await on_step("transcribe", "done", f"{segs} 段")
    except Exception as e:
        await on_step("transcribe", "failed", str(e)[:100])
        return None

    # ── Step 3: frames ─────────────────────────────────
    await on_step("frames", "running", "提取关键帧...")
    try:
        from vk_cli import frame_analyzer
        vf = list(DOWNLOADS_DIR.glob(f"{vid}.mp4"))
        if not vf:
            raise RuntimeError("未找到视频文件")
        fd = FRAMES_DIR / vid
        exist_frames = list(fd.glob("*.jpg")) if fd.exists() else []
        if len(exist_frames) > 10:
            await on_step("frames", "done", f"已缓存 ({len(exist_frames)} 帧)")
        else:
            await on_step("frames", "running", "FFmpeg 抽帧中...")
            fl = await asyncio.to_thread(frame_analyzer.extract_keyframes, str(vf[0]), vid, 3.0)
            await on_step("frames", "done", f"{len(fl)} 帧")
    except Exception as e:
        await on_step("frames", "failed", str(e)[:100])

    # ── Step 4: parse ──────────────────────────────────
    await on_step("parse", "running", "LLM 解析知识点...")
    try:
        from vk_cli import knowledge_parser
        tp = TRANSCRIPTS_DIR / f"{vid}_transcript.json"
        if not tp.exists():
            raise RuntimeError("转写结果不存在")
        po = EXTRACTED_DIR / f"{vid}_parsed_knowledge.json"
        if po.exists():
            kps = len(json.loads(po.read_text(encoding="utf-8")).get("knowledge_points", []))
            await on_step("parse", "done", f"已缓存 ({kps} 知识点)")
        else:
            r = await asyncio.to_thread(knowledge_parser.parse_transcript, str(tp), None)
            kps = len(r.get("knowledge_points", []))
            await on_step("parse", "done", f"{kps} 知识点")
    except Exception as e:
        await on_step("parse", "failed", str(e)[:100])

    # ── Step 5: extract ────────────────────────────────
    await on_step("extract", "running", "元数据提取...")
    try:
        from vk_cli.extractor import extract_all
        ko = EXTRACTED_DIR / f"{vid}_knowledge.json"
        if ko.exists():
            await on_step("extract", "done", "已缓存")
        else:
            urls = [{"url": pure_url, "label": "", "platform": "auto"}]
            files = await asyncio.to_thread(extract_all, urls)
            await on_step("extract", "done", f"{len(files)} 文件")
    except Exception as e:
        await on_step("extract", "done", f"跳过 ({str(e)[:40]})")

    await on_step("auto_done", "done", f"自动提取完成")
    return vid


async def run_stage(vid: str, stage: str, on_step: StepCallback,
                    custom_video_path: str = None):
    """运行单个手动阶段。

    参数:
        vid: 视频 ID（由 run_auto_steps 返回）
        stage: 'synthesize' | 'script' | 'edit'
        on_step: SSE 回调
        custom_video_path: edit 阶段可选的自定义视频路径
    """
    if stage == "synthesize":
        await on_step("synthesize", "running", "知识整理...")
        try:
            fw_out = await asyncio.to_thread(_build_single_framework, vid)
            chars = _content_length(fw_out)
            await on_step("synthesize", "done", f"{chars} 字符")
        except Exception as e:
            await on_step("synthesize", "failed", str(e)[:100])

    elif stage == "script":
        await on_step("script", "running", "生成分镜脚本...")
        try:
            fw_path = OUTPUT_DIR / "synthesized" / f"{vid}_knowledge_framework.md"
            sc_out = await asyncio.to_thread(_build_single_script, vid, fw_path)
            chars = _content_length(sc_out)
            await on_step("script", "done", f"{chars} 字符")
        except Exception as e:
            await on_step("script", "failed", str(e)[:100])

    elif stage == "edit":
        await on_step("edit", "running", "合成预览视频...")
        try:
            from vk_cli.editor import assemble

            # 确定视频源：自定义 > 下载原视频
            video_source = custom_video_path
            if not video_source:
                vf = list(DOWNLOADS_DIR.glob(f"{vid}.mp4"))
                if vf:
                    video_source = str(vf[0])

            # 优先使用当前视频的帧目录
            frame_dirs = [d for d in FRAMES_DIR.glob("*/") if d.name == vid]
            if not frame_dirs:
                frame_dirs = sorted(FRAMES_DIR.glob("*/"))

            # 获取音频
            audio_path = None
            for ext in ("*.mp3", "*.m4a"):
                for candidate in DOWNLOADS_DIR.glob(f"{vid}_audio{ext}"):
                    audio_path = str(candidate)
                    break
                if audio_path:
                    break

            result = await asyncio.to_thread(
                assemble,
                audio_path=audio_path,
                screen_recording=video_source,
                subtitle_path=None,
                output_name=f"{vid}_preview",
            )
            if result:
                size_mb = result.stat().st_size / 1048576
                await on_step("edit", "done", f"{size_mb:.1f}MB")
            else:
                await on_step("edit", "done", "跳过 (无可用输入)")
        except Exception as e:
            await on_step("edit", "failed", str(e)[:100])

    else:
        await on_step(stage, "failed", f"未知阶段: {stage}")
        return

    await on_step("complete", "done", f"阶段 {stage} 完成")


async def run_pipeline(url: str, on_step: StepCallback):
    """【兼容】完整 8 步流水线。等价于 auto_steps + 全部手动阶段。"""
    vid = await run_auto_steps(url, on_step)
    if vid is None:
        return
    for stage in ("synthesize", "script", "edit"):
        await run_stage(vid, stage, on_step)
