#!/usr/bin/env python3
"""
Video Knowledge CLI — 视频知识提取与自动化制作工具 v2.0

用法:
    python -m vk_cli.main download --url URL      # 下载视频+音频
    python -m vk_cli.main transcribe --audio PATH # ASR 逐字稿
    python -m vk_cli.main frames --video PATH     # 关键帧提取+画面分析
    python -m vk_cli.main parse --transcript PATH # 逐字稿→结构化知识
    python -m vk_cli.main extract                 # (兼容旧) 元数据提取
    python -m vk_cli.main synthesize              # 深度融合知识体系
    python -m vk_cli.main script                  # 生成≥30分钟脚本
    python -m vk_cli.main edit                    # 多轨视频剪辑
    python -m vk_cli.main run                     # 一键跑通全流程
    python -m vk_cli.main status                  # 查看流水线状态
    python -m vk_cli.main reset [step]            # 重置步骤
"""

import sys
import io
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
if sys.stderr.encoding != 'utf-8':
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

try:
    import click
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    console = Console()
    HAS_RICH = True
except ImportError:
    HAS_RICH = False
    console = None

from vk_cli.config import URLS_FILE
from vk_cli.state import PipelineState
from vk_cli.extractor import extract_all, load_urls, detect_platform
from vk_cli.synthesizer import synthesize
from vk_cli.scriptgen import generate_script, generate_script_chapter_by_chapter
from vk_cli.editor import assemble, ffmpeg_available
from vk_cli.universal_extractor import needs_browser_extraction


def _banner():
    if HAS_RICH:
        console.print(Panel.fit("[bold cyan]Video Knowledge CLI[/bold cyan]  v2.0", border_style="cyan"))
    else:
        print("=" * 52)
        print("  Video Knowledge CLI  v2.0")
        print("=" * 52)

def _ok(msg):     print(f"\u2705 {msg}")
def _warn(msg):   print(f"\u26a0 {msg}")
def _err(msg):    print(f"\u274c {msg}")


@click.group()
def cli():
    pass


# ── download ─────────────────────────────────────────────
@cli.command()
@click.option("--url", "-u", required=True, help="视频URL")
@click.option("--audio-only", is_flag=True, help="仅下载音频")
def download(url, audio_only):
    """下载视频/音频到 output/downloads/（自动适配任何平台）"""
    _banner()
    from vk_cli import downloader
    from vk_cli.config import resolve_video_id
    state = PipelineState()
    vid = resolve_video_id(url)

    if audio_only:
        result = downloader.download_audio_only(url, vid)
    else:
        # 使用通用下载：yt-dlp 优先，浏览器自动化回退
        result = downloader.download_universal(url, vid)

    if "error" in result:
        state.fail_step("download", result["error"])
        _err(result["error"])
    else:
        method = result.get('method', 'unknown')
        platform = result.get('platform', 'auto')
        state.complete_step("download", output_files=[
            result.get("audio_path", ""),
            result.get("video_path", ""),
        ], title=result.get("title"), duration=result.get("duration_seconds"),
           method=method, platform=platform)
        _ok(f"下载完成 [{method}@{platform}]: {result.get('title', vid)}")

# ── transcribe ───────────────────────────────────────────
@cli.command()
@click.option("--audio", "-a", required=True, help="音频文件路径")
@click.option("--vid", "-v", default=None, help="视频ID")
@click.option("--model", default=None, help="Whisper 模型 (tiny/base/small/medium/large)")
def transcribe_cmd(audio, vid, model):
    """ASR 语音转写 → output/transcripts/"""
    _banner()
    from vk_cli import transcriber
    state = PipelineState()
    vid = vid or Path(audio).stem.replace("_audio", "")

    result = transcriber.transcribe(audio, vid, model_size=model)
    state.complete_step("transcribe", output_files=[
        result.get("transcript_path", ""),
        result.get("srt_path", ""),
    ], segments=len(result.get("segments", [])), duration=result.get("duration_seconds"))
    _ok(f"转写完成: {len(result.get('segments',[]))} 段")

# ── frames ───────────────────────────────────────────────
@cli.command()
@click.option("--video", "-v", required=True, help="视频文件路径")
@click.option("--vid", default=None, help="视频ID")
@click.option("--interval", default=3.0, type=float, help="抽帧间隔(秒)")
@click.option("--analyze/--no-analyze", default=True, help="是否LLM画面分析")
def frames(video, vid, interval, analyze):
    """关键帧提取 + 画面分析 → output/frames/"""
    _banner()
    from vk_cli import frame_analyzer
    state = PipelineState()
    vid = vid or Path(video).stem.replace("_audio", "").replace(".mp4", "")

    frames_list = frame_analyzer.extract_keyframes(video, vid, interval)
    if analyze and frames_list:
        result = frame_analyzer.analyze_frames_with_llm(frames_list, vid)
    else:
        result = {"frame_analyses": [], "full_analysis": "", "frame_count": len(frames_list)}

    state.complete_step("frames", output_files=[
        f"frames/{vid}/",
    ], frame_count=len(frames_list), analyzed=bool(analyze))
    _ok(f"帧提取完成: {len(frames_list)} 帧")

# ── parse ────────────────────────────────────────────────
@cli.command()
@click.option("--transcript", "-t", required=True, help="逐字稿 JSON 路径")
@click.option("--frames", "-f", default=None, help="画面分析 JSON 路径（可选）")
def parse_cmd(transcript, frames):
    """LLM 解析逐字稿 → 结构化知识点"""
    _banner()
    from vk_cli import knowledge_parser
    state = PipelineState()

    result = knowledge_parser.parse_transcript(transcript, frames)
    kp_count = len(result.get("knowledge_points", []))
    state.complete_step("parse", output_files=[
        f"{result.get('video_id','')}_parsed_knowledge.json",
    ], knowledge_points=kp_count)
    _ok(f"知识解析完成: {kp_count} 个知识点")

# ── extract (兼容旧) ─────────────────────────────────────
@cli.command()
@click.option("--url", "-u", multiple=True)
@click.option("--file", "-f", default=None)
@click.option("--reset", is_flag=True)
def extract(url, file, reset):
    """(兼容) 元数据层提取 → output/extracted/*.json"""
    _banner()
    state = PipelineState()
    if reset:
        state.reset_step("extract")
    urls = []
    if url:
        for u in url:
            urls.append({"url": u, "label": "", "platform": detect_platform(u)})
    else:
        urls = load_urls()
    if not urls:
        _warn(f"未找到URL。编辑 {URLS_FILE}")
        return
    print(f"\n📋 {len(urls)} 个链接待提取\n")
    output_files = extract_all(urls)
    state.complete_step("extract", output_files=[f.name for f in output_files],
                        quality="METADATA_ONLY", extracted_count=len(output_files))
    _ok(f"提取完成 — {len(output_files)} 个文件")

# ── synthesize ───────────────────────────────────────────
@cli.command()
@click.option("--api-key", default=None)
@click.option("--api-base", default=None)
@click.option("--model", default=None)
def synthesize_cmd(api_key, api_base, model):
    """深度融合多源知识 → knowledge_framework.md"""
    _banner()
    state = PipelineState()
    try:
        synthesize(api_key, api_base, model)
        state.complete_step("synthesize", output_files=["knowledge_framework.md"])
        _ok("知识体系融合完成")
    except Exception as e:
        state.fail_step("synthesize", str(e))
        _err(f"融合失败: {e}")

# ── script ───────────────────────────────────────────────
@cli.command()
@click.option("--style", default="轻松科普")
@click.option("--audience", default="零基础学习者")
@click.option("--duration", default=0, type=int, help="目标时长(分钟)，0=内容自适应")
@click.option("--api-key", default=None)
@click.option("--api-base", default=None)
@click.option("--model", default=None)
def script(style, audience, duration, api_key, api_base, model):
    """生成分镜脚本 → output/scripts/"""
    _banner()
    state = PipelineState()
    try:
        if duration == 0:
            generate_script_chapter_by_chapter(style=style, audience=audience,
                        api_key=api_key, api_base=api_base, model=model)
        else:
            generate_script(style=style, audience=audience, target_duration=duration,
                        api_key=api_key, api_base=api_base, model=model)
        state.set_config(target_duration_minutes=duration, style=style, audience=audience)
        state.complete_step("script", output_files=["shot_script.md", "voiceover_full.txt"])
        _ok("脚本生成完成")
    except Exception as e:
        state.fail_step("script", str(e))
        _err(f"脚本生成失败: {e}")

# ── edit ─────────────────────────────────────────────────
@cli.command()
@click.option("--audio", "-a", default=None, help="口播录音")
@click.option("--screen", "-s", default=None, help="电脑录屏")
@click.option("--subtitle", default=None, help="SRT 字幕")
@click.option("--bgm", default=None, help="背景音乐")
@click.option("--output", "-o", default="final")
def edit(audio, screen, subtitle, bgm, output):
    """多轨视频剪辑 → output/video/final.mp4"""
    _banner()
    state = PipelineState()
    use_opencv = not ffmpeg_available()
    if use_opencv:
        print("  ℹ FFmpeg 未安装，使用 OpenCV 帧序列合成")
    result = assemble(audio_path=audio, screen_recording=screen,
                      subtitle_path=subtitle, bgm_path=bgm, output_name=output)
    if result:
        state.complete_step("edit", output_files=[result.name])
    else:
        state.fail_step("edit", "剪辑未完成")

# ── status ───────────────────────────────────────────────
@cli.command()
def status():
    """查看流水线状态"""
    _banner()
    state = PipelineState()
    data = state.data
    if HAS_RICH:
        table = Table(title="流水线状态")
        table.add_column("步骤", style="cyan", width=14)
        table.add_column("状态", style="magenta", width=14)
        table.add_column("产物", style="green")
        icons = {"completed": "\u2705", "failed": "\u274c", "pending": "\u23f3", "in_progress": "\U0001f504"}
        for step, info in data.get("steps", {}).items():
            s = info.get("status", "pending")
            files = [f for f in info.get("output_files", []) if f]
            table.add_row(step, f"{icons.get(s, '❓')} {s}", "\n".join(files[:3]) or "—")
        console.print(table)
        if data.get("known_issues"):
            console.print("\n[bold yellow]已知问题[/bold yellow]")
            for i in data["known_issues"]:
                console.print(f"  • {i}")
    else:
        for step, info in data.get("steps", {}).items():
            print(f"  {step}: {info.get('status')}")

# ── universal ────────────────────────────────────────────
@cli.command()
@click.option("--url", "-u", required=True, help="任意平台视频URL")
@click.option("--screenshots/--no-screenshots", default=True, help="是否截图")
def universal(url, screenshots):
    """通用浏览器提取（调试用）— 测试任何URL的提取能力"""
    _banner()
    from vk_cli.universal_extractor import extract_universal
    import json as _json

    if not needs_browser_extraction(url):
        print(f"  ℹ 该平台可能已受 yt-dlp 支持，但依然可测试:")

    result = extract_universal(url)
    print()
    print(_json.dumps(result, ensure_ascii=False, indent=2, default=str))

    if "error" not in result and result.get("video_path"):
        _ok(f"提取成功！视频: {result.get('video_path')}")
    elif "error" in result:
        _err(f"提取失败: {result['error']}")

# ── reset ────────────────────────────────────────────────
@cli.command()
@click.argument("step", required=False, default=None)
def reset(step):
    """重置步骤（不填则全部重置）"""
    _banner()
    state = PipelineState()
    all_steps = ["download","transcribe","frames","parse","extract","synthesize","script","edit"]
    if step:
        state.reset_step(step)
        _ok(f"已重置: {step}")
    else:
        for s in all_steps:
            state.reset_step(s)
        _ok("已重置全部")

# ── run ──────────────────────────────────────────────────
@cli.command()
@click.option("--audio", "-a", default=None, help="口播录音路径")
@click.option("--from", "start_from", default="download",
              type=click.Choice(["download","transcribe","frames","parse","extract","synthesize","script","edit"]))
@click.option("--url", "-u", default=None, help="单个视频URL（download步骤使用）")
@click.pass_context
def run(ctx, audio, start_from, url):
    """一键跑通流水线"""
    _banner()
    if HAS_RICH:
        console.print("[bold]\U0001f680 启动流水线[/bold]\n")
    else:
        print("\n\U0001f680 启动流水线\n")

    steps = [
        ("download",    "\U0001f4e5 视频下载"),
        ("transcribe",  "\U0001f399 ASR转写"),
        ("frames",      "\U0001f5bc 画面分析"),
        ("parse",       "\U0001f9e0 知识解析"),
        ("extract",     "\U0001f4cb 元数据提取"),
        ("synthesize",  "\U0001f9e0 知识融合"),
        ("script",      "\U0001f4dd 脚本生成"),
        ("edit",        "\U0001f3ac 视频剪辑"),
    ]

    started = False
    failed = False
    for step_name, label in steps:
        if not started and step_name != start_from:
            continue
        started = True

        s = PipelineState()
        if s.get_step_status(step_name) == "completed":
            if HAS_RICH:
                console.print(f"[dim]{label} — 已完成，跳过[/dim]")
            else:
                print(f"{label} — 已完成，跳过")
            continue

        print()
        if HAS_RICH:
            console.print(f"[bold cyan]{label}[/bold cyan]")
        else:
            print(label)

        try:
            if step_name == "download":
                if url:
                    ctx.invoke(download, url=url, audio_only=False)
                else:
                    _warn("需要 --url 参数")
            elif step_name == "transcribe":
                # 自动找 download 步骤产出的音频
                state_data = PipelineState().data
                dl = state_data.get("steps",{}).get("download",{})
                audio_files = dl.get("output_files", [])
                audio_path = None
                for af in audio_files:
                    if af and ("audio" in af.lower() or af.endswith(('.mp3', '.m4a', '.wav', '.flac', '.ogg'))):
                        audio_path = f"output/downloads/{af}" if "/" not in af else af
                        if Path(af).exists():
                            audio_path = af
                            break
                        if Path(audio_path).exists():
                            break
                # 没找到音频文件？尝试从视频中提取
                if not audio_path:
                    for vf in audio_files:
                        if vf and vf.endswith('.mp4') and Path(vf).exists():
                            print("  🔄 未找到音频，从视频中提取...")
                            from vk_cli.downloader import extract_audio_from_video
                            vid = Path(vf).stem.replace("_audio", "")
                            audio_path = extract_audio_from_video(vf, vid)
                            if audio_path:
                                break
                if audio_path:
                    ctx.invoke(transcribe_cmd, audio=audio_path, vid=None, model=None)
                else:
                    _err("未找到音频文件，请先运行 download")
            elif step_name == "frames":
                state_data = PipelineState().data
                dl = state_data.get("steps",{}).get("download",{})
                video_files = dl.get("output_files", [])
                video_path = None
                for vf in video_files:
                    if vf and vf.endswith(".mp4"):
                        video_path = f"output/downloads/{vf}" if "/" not in vf else vf
                        if Path(vf).exists(): video_path = vf; break
                        if Path(video_path).exists(): break
                if video_path:
                    ctx.invoke(frames, video=video_path, vid=None, interval=3.0, analyze=True)
                else:
                    _warn("无视频文件，跳过帧分析")
            elif step_name == "parse":
                state_data = PipelineState().data
                tr = state_data.get("steps",{}).get("transcribe",{})
                tr_files = tr.get("output_files", [])
                tr_path = None
                for tf in tr_files:
                    if tf and "transcript" in tf.lower():
                        tr_path = f"output/transcripts/{tf}" if "/" not in tf else tf
                        if Path(tf).exists(): tr_path = tf; break
                        if Path(tr_path).exists(): break
                if tr_path:
                    ctx.invoke(parse_cmd, transcript=tr_path, frames=None)
                else:
                    _warn("无逐字稿文件，跳过知识解析")
            elif step_name == "extract":
                ctx.invoke(extract, url=(), file=None, reset=False)
            elif step_name == "synthesize":
                ctx.invoke(synthesize_cmd, api_key=None, api_base=None, model=None)
            elif step_name == "script":
                ctx.invoke(script, style="轻松科普", audience="零基础学习者",
                          duration=30, api_key=None, api_base=None, model=None)
            elif step_name == "edit":
                ctx.invoke(edit, audio=audio, screen=None, subtitle=None, bgm=None, output="final")
        except Exception as e:
            _err(f"{label} 失败: {e}")
            failed = True
            break

    if failed:
        _warn("流水线中断（部分步骤未完成）")
    else:
        _ok("流水线结束")


if __name__ == "__main__":
    cli()
