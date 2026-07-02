"""流水线状态管理 — 断点续跑 + 步骤追踪."""
import json
from datetime import datetime, timezone, timedelta
from .config import STATE_FILE

CST = timezone(timedelta(hours=8))


class PipelineState:
    """读写 pipeline_state.json，追踪每一步的状态与产物."""

    def __init__(self, pipeline_id: str = None, project_name: str = None):
        self.file = STATE_FILE
        if self.file.exists():
            self.data = json.loads(self.file.read_text(encoding="utf-8"))
        else:
            self.data = {
                "pipeline_id": pipeline_id or f"vk-{datetime.now(CST).strftime('%Y%m%d-%H%M%S')}",
                "project_name": project_name or "视频知识提取",
                "created_at": datetime.now(CST).isoformat(),
                "updated_at": datetime.now(CST).isoformat(),
                "config": {},
                "steps": {
                    "download":    {"status": "pending"},
                    "transcribe":  {"status": "pending"},
                    "frames":      {"status": "pending"},
                    "parse":       {"status": "pending"},
                    "extract":     {"status": "pending"},
                    "synthesize":  {"status": "pending"},
                    "script":      {"status": "pending"},
                    "edit":        {"status": "pending"},
                },
                "current_step": None,
                "known_issues": [],
            }
        self._save()

    # ── 内部 ────────────────────────────────
    def _save(self):
        self.data["updated_at"] = datetime.now(CST).isoformat()
        self.file.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    # ── 公共 API ────────────────────────────
    def set_config(self, **kwargs):
        self.data["config"].update(kwargs)
        self._save()

    def complete_step(self, step: str, output_files: list = None, **meta):
        self.data["steps"][step]["status"] = "completed"
        if output_files:
            self.data["steps"][step]["output_files"] = output_files
        self.data["steps"][step].update(meta)
        self.data["current_step"] = step
        self._save()

    def fail_step(self, step: str, error: str):
        self.data["steps"][step]["status"] = "failed"
        self.data["steps"][step]["error"] = error
        self._save()

    def add_issue(self, issue: str):
        if issue not in self.data.get("known_issues", []):
            self.data.setdefault("known_issues", []).append(issue)
        self._save()

    def get_step_status(self, step: str) -> str:
        return self.data["steps"].get(step, {}).get("status", "pending")

    def reset_step(self, step: str):
        self.data["steps"][step] = {"status": "pending"}
        self._save()
