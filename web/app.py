"""
FastAPI Web 应用 — 视频知识提取系统（分阶段交互版）

启动: python -m uvicorn web.app:app --host 0.0.0.0 --port 8000
"""
import asyncio
import json
import sys
import shutil
from pathlib import Path

# 确保项目根目录在 sys.path
PROJECT_ROOT = Path(__file__).parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI, Request, Query, UploadFile, File
from fastapi.responses import StreamingResponse, FileResponse, HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles

from web.pipeline_runner import run_auto_steps, run_stage, STEPS
from vk_cli.config import DOWNLOADS_DIR, TRANSCRIPTS_DIR, FRAMES_DIR, OUTPUT_DIR

APP_DIR = Path(__file__).parent
app = FastAPI(title="视频知识提取系统", version="3.0")

# 静态文件 & 模板
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")


# ── SSE 辅助 ──────────────────────────────────────────────

def _make_sse(queue: asyncio.Queue, coro, vid_override: str = None):
    """创建 SSE 事件流，后台运行 coro(on_step)，通过 queue 推送事件。
    vid_override: 手动阶段传入的 vid（自动阶段从事件中解析）
    """

    async def on_step(step_name: str, status: str, detail: str):
        await queue.put({
            "event": "step_update",
            "data": json.dumps({
                "step": step_name,
                "status": status,
                "detail": detail,
            }, ensure_ascii=False),
        })

    async def event_stream(extra_complete=False):
        task = asyncio.create_task(coro(on_step))
        vid = vid_override  # 优先使用外部传入的 vid
        done_received = False

        while not done_received:
            try:
                msg = await asyncio.wait_for(queue.get(), timeout=2.0)
                yield f"event: {msg['event']}\ndata: {msg['data']}\n\n"
                data = json.loads(msg["data"])
                if data.get("step") == "_vid":
                    vid = data.get("detail", "")
                if data.get("step") == "auto_done" or data.get("step") == "complete":
                    done_received = True
            except asyncio.TimeoutError:
                # 检查协程是否已异常结束（如步骤失败提前返回）
                if task.done():
                    done_received = True
                yield f": heartbeat\n\n"

        await task

        # 收集输出信息
        frame_dir = FRAMES_DIR / vid if vid else None
        frame_count = len(list(frame_dir.glob("*.jpg"))) if frame_dir and frame_dir.exists() else 0
        kp_count = 0
        if vid:
            kp_file = OUTPUT_DIR / "extracted" / f"{vid}_parsed_knowledge.json"
            if kp_file.exists():
                kp_count = len(json.loads(kp_file.read_text(encoding="utf-8")).get("knowledge_points", []))

        yield f"event: output_ready\ndata: {json.dumps({'vid': vid, 'frame_count': frame_count, 'kp_count': kp_count}, ensure_ascii=False)}\n\n"

    return event_stream


# ── 页面 ───────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"steps": STEPS[:5]})


# ── 自动步骤 1-5 ──────────────────────────────────────────

@app.get("/api/process")
async def process_video(url: str = Query(..., description="视频 URL")):
    """运行自动步骤 1-5，返回 SSE 进度流。"""
    queue: asyncio.Queue = asyncio.Queue()
    event_stream = _make_sse(queue, lambda cb: run_auto_steps(url, cb))
    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


# ── 手动阶段 ──────────────────────────────────────────────

@app.get("/api/stage/{stage}")
async def run_manual_stage(stage: str, vid: str = Query(..., description="视频 ID"),
                           custom_path: str = Query(None, description="自定义视频路径（edit阶段）")):
    """运行单个手动阶段，返回 SSE 进度。stage: synthesize | script | edit"""
    if stage not in ("synthesize", "script", "edit"):
        return {"error": f"无效阶段: {stage}"}
    queue: asyncio.Queue = asyncio.Queue()
    event_stream = _make_sse(queue, lambda cb: run_stage(vid, stage, cb, custom_video_path=custom_path), vid_override=vid)
    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


# ── 资源 API ──────────────────────────────────────────────

@app.get("/api/frames/{vid}")
async def list_frames(vid: str):
    """返回帧文件列表 JSON。"""
    fd = FRAMES_DIR / vid
    if not fd.exists():
        return JSONResponse({"frames": [], "count": 0})
    frames = sorted([f.name for f in fd.glob("*.jpg")])
    return JSONResponse({"frames": frames, "count": len(frames), "vid": vid})


@app.get("/api/frame/{vid}/{filename}")
async def get_frame(vid: str, filename: str):
    """返回单帧图片。"""
    path = FRAMES_DIR / vid / filename
    if not path.exists():
        return {"error": "帧不存在"}
    return FileResponse(str(path), media_type="image/jpeg")


@app.get("/api/transcript/{vid}")
async def get_transcript(vid: str):
    """返回格式化的转写内容。"""
    ts_file = TRANSCRIPTS_DIR / f"{vid}_transcript.json"
    if not ts_file.exists():
        return JSONResponse({"error": "转写文件不存在", "vid": vid}, status_code=404)

    data = json.loads(ts_file.read_text(encoding="utf-8"))
    segments = data.get("segments", [])
    lines = []
    for seg in segments:
        start = seg.get("start", 0)
        end = seg.get("end", 0)
        text = seg.get("text", "").strip()
        if text:
            m, s = divmod(int(start), 60)
            lines.append(f"[{m:02d}:{s:02d}] {text}")

    return JSONResponse({
        "vid": vid,
        "segments_count": len(segments),
        "full_text": "\n".join(lines),
        "title": data.get("title", vid),
    })


@app.post("/api/upload/{vid}")
async def upload_video(vid: str, file: UploadFile = File(...)):
    """上传本地视频用于剪辑。"""
    # 验证文件类型
    ext = Path(file.filename or "video.mp4").suffix.lower()
    if ext not in (".mp4", ".mov", ".avi", ".mkv", ".webm"):
        return JSONResponse({"error": f"不支持的格式: {ext}"}, status_code=400)

    # 保存到下载目录
    out_path = DOWNLOADS_DIR / f"{vid}_uploaded{ext}"
    with open(out_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    return JSONResponse({
        "vid": vid,
        "path": str(out_path),
        "filename": out_path.name,
        "size": out_path.stat().st_size,
    })


@app.get("/api/reference/{vid}")
async def get_reference_video(vid: str):
    """返回参考视频（原始下载视频）。"""
    vf = list(DOWNLOADS_DIR.glob(f"{vid}.mp4"))
    if not vf:
        return JSONResponse({"error": "参考视频不存在"}, status_code=404)
    return FileResponse(
        str(vf[0]),
        media_type="video/mp4",
        filename=f"{vid}_reference.mp4",
    )


# ── 下载 ───────────────────────────────────────────────────

@app.get("/api/download/knowledge")
async def download_knowledge(vid: str = Query(None, description="视频ID")):
    """下载知识框架 MD。"""
    if vid:
        path = OUTPUT_DIR / "synthesized" / f"{vid}_knowledge_framework.md"
    else:
        path = OUTPUT_DIR / "synthesized/knowledge_framework.md"
    if not path.exists():
        return {"error": "文件尚未生成，请先完成流水线"}
    return FileResponse(str(path), media_type="text/markdown; charset=utf-8", filename=path.name)


@app.get("/api/download/script")
async def download_script(vid: str = Query(None, description="视频ID")):
    """下载分镜脚本 MD。"""
    if vid:
        path = OUTPUT_DIR / "scripts" / f"{vid}_shot_script.md"
    else:
        path = OUTPUT_DIR / "scripts/shot_script.md"
    if not path.exists():
        return {"error": "文件尚未生成，请先完成流水线"}
    return FileResponse(str(path), media_type="text/markdown; charset=utf-8", filename=path.name)


@app.get("/api/download/voiceover")
async def download_voiceover(vid: str = Query(..., description="视频ID")):
    """下载口播稿。"""
    path = OUTPUT_DIR / "scripts" / f"{vid}_voiceover.txt"
    if not path.exists():
        return {"error": "文件尚未生成"}
    return FileResponse(str(path), media_type="text/plain; charset=utf-8", filename=path.name)


if __name__ == "__main__":
    import uvicorn, os
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
