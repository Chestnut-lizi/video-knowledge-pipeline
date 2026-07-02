/**
 * 视频知识提取系统 — 分阶段交互逻辑
 */
let eventSource = null;
let isProcessing = false;
let currentVid = null;
let editMode = null;       // 'reference' | 'upload'
let uploadedVideoPath = null;
let pipelineDone = false;  // 防止 SSE 重连重复执行

const logLines = [];

// ── 工具函数 ──────────────────────────────────────────

function log(msg, isError) {
    const now = new Date().toLocaleTimeString();
    const line = `[${now}] ${msg}`;
    logLines.push({ line, isError });
    const el = document.getElementById("logOutput");
    if (!el) return;
    const div = document.createElement("div");
    div.className = isError ? "log-entry log-error" : "log-entry";
    div.textContent = line;
    el.appendChild(div);
    el.scrollTop = el.scrollHeight;
    document.getElementById("logSection").style.display = "block";
}

function setStepStatus(stepId, status, detail) {
    const card = document.getElementById(`step-${stepId}`);
    if (!card) return;
    card.classList.remove("running", "done", "failed");
    const icons = card.querySelectorAll(".step-icon > span");
    icons.forEach(icon => icon.style.display = "none");

    if (status === "running") {
        card.classList.add("running");
        card.querySelector(".icon-running").style.display = "";
    } else if (status === "done") {
        card.classList.add("done");
        card.querySelector(".icon-done").style.display = "";
    } else if (status === "failed") {
        card.classList.add("failed");
        card.querySelector(".icon-failed").style.display = "";
    } else {
        card.querySelector(".icon-pending").style.display = "";
    }

    const detailEl = document.getElementById(`detail-${stepId}`);
    if (detailEl) detailEl.textContent = detail || "";
}

// ── SSE 通用处理 ───────────────────────────────────────

function createSSE(url, onStep, onComplete) {
    if (eventSource) { eventSource.close(); eventSource = null; }

    eventSource = new EventSource(url);

    eventSource.addEventListener("step_update", (e) => {
        try {
            const data = JSON.parse(e.data);
            if (data.step === "_vid") {
                currentVid = data.detail;
                log(`任务ID: ${currentVid}`);
                return;
            }
            if (onStep) onStep(data);
        } catch (err) {
            log(`解析事件失败: ${err}`, true);
        }
    });

    eventSource.addEventListener("output_ready", (e) => {
        try {
            const data = JSON.parse(e.data);
            closeSSE();  // 阻止浏览器自动重连
            if (onComplete) onComplete(data);
        } catch (err) {
            log(`解析输出事件失败: ${err}`, true);
        }
    });

    eventSource.onerror = () => {
        // output_ready 后主动关闭，不重连
        closeSSE();
    };

    return eventSource;
}

function closeSSE() {
    if (eventSource) {
        eventSource.close();
        eventSource = null;
    }
}

// ── 自动提取 ──────────────────────────────────────────

async function startProcess() {
    if (isProcessing) return;

    const urlInput = document.getElementById("urlInput");
    const url = urlInput.value.trim();
    if (!url) { alert("请粘贴视频链接"); return; }

    isProcessing = true;
    document.getElementById("startBtn").disabled = true;

    // 提取纯 URL
    const urlMatch = url.match(/https?:\/\/[^\s]+/);
    const pureUrl = urlMatch ? urlMatch[0].replace(/[;；，,。.]+$/, '') : url;

    // 重置 UI
    pipelineDone = false;
    document.getElementById("logOutput").innerHTML = "";
    logLines.length = 0;
    document.getElementById("manualSection").style.display = "none";
    document.getElementById("outputSection").style.display = "none";
    document.getElementById("transcriptSection").style.display = "none";
    document.getElementById("framesSection").style.display = "none";
    document.getElementById("editPanel").style.display = "none";
    document.getElementById("btnStartEdit").style.display = "none";
    document.getElementById("uploadArea").style.display = "none";
    editMode = null;
    uploadedVideoPath = null;
    currentVid = null;

    // 手动按钮重置
    document.getElementById("btnSynthesize").disabled = false;
    document.getElementById("btnScript").disabled = true;
    document.getElementById("btnEdit").disabled = true;
    document.getElementById("statusSynthesize").textContent = "";
    document.getElementById("statusScript").textContent = "";
    document.getElementById("statusEdit").textContent = "";

    log(`开始处理: ${pureUrl}`);

    ["download","transcribe","frames","parse","extract"].forEach(id => {
        setStepStatus(id, "pending", "等待中");
    });

    closeSSE();

    const encodedUrl = encodeURIComponent(pureUrl);
    createSSE(`/api/process?url=${encodedUrl}`, (data) => {
        // 实时更新步骤卡片
        if (["download","transcribe","frames","parse","extract"].includes(data.step)) {
            setStepStatus(data.step, data.status, data.detail);
        }
        log(`[${data.step}] ${data.status}: ${data.detail}`, data.status === "failed");
    }, (data) => {
        log(`自动提取完成: vid=${data.vid}, frames=${data.frame_count}, KPs=${data.kp_count}`);
        finishAutoSteps(data);
    });
}

function finishAutoSteps(data) {
    if (pipelineDone) return;  // 防止 SSE 重连重复执行
    pipelineDone = true;
    isProcessing = false;
    closeSSE();  // 彻底断开 SSE
    document.getElementById("startBtn").disabled = false;
    currentVid = data.vid;

    if (!currentVid) {
        log("自动提取失败，请检查链接", true);
        return;
    }

    // 显示手动操作区
    document.getElementById("manualSection").style.display = "block";

    // 加载逐字稿
    fetchTranscript(currentVid);

    // 加载帧图库
    if (data.frame_count > 0) {
        fetchFrames(currentVid);
    }
}

// ── 逐字稿 ────────────────────────────────────────────

async function fetchTranscript(vid) {
    try {
        const resp = await fetch(`/api/transcript/${vid}`);
        const data = await resp.json();
        if (data.error) {
            log(`逐字稿: ${data.error}`, true);
            return;
        }

        document.getElementById("transcriptMeta").textContent =
            `${data.segments_count} 段`;
        document.getElementById("transcriptContent").textContent = data.full_text;
        document.getElementById("transcriptSection").style.display = "block";
        log(`逐字稿已加载: ${data.segments_count} 段`);
    } catch (err) {
        log(`加载逐字稿失败: ${err}`, true);
    }
}

// ── 关键帧图库 ────────────────────────────────────────

async function fetchFrames(vid) {
    try {
        const resp = await fetch(`/api/frames/${vid}`);
        const data = await resp.json();
        if (data.count === 0) {
            log("无关键帧");
            return;
        }

        document.getElementById("framesMeta").textContent =
            `${data.count} 帧`;
        const grid = document.getElementById("framesGrid");
        grid.innerHTML = "";

        // 分批加载（每次 20 帧）
        const batchSize = 20;
        let loaded = 0;

        function loadBatch() {
            const end = Math.min(loaded + batchSize, data.frames.length);
            for (let i = loaded; i < end; i++) {
                const frame = data.frames[i];
                const card = document.createElement("div");
                card.className = "frame-card";
                card.onclick = () => openFrameModal(vid, frame);

                const img = document.createElement("img");
                img.src = `/api/frame/${vid}/${frame}`;
                img.alt = frame;
                img.loading = "lazy";
                img.onerror = () => { card.style.display = "none"; };

                const label = document.createElement("div");
                label.className = "frame-label";
                label.textContent = frame.replace("frame_", "").replace(".jpg", "");

                card.appendChild(img);
                card.appendChild(label);
                grid.appendChild(card);
            }
            loaded = end;

            if (loaded < data.frames.length) {
                // 使用 IntersectionObserver 触发下一批
                const sentinel = grid.lastElementChild;
                const observer = new IntersectionObserver((entries) => {
                    if (entries[0].isIntersecting) {
                        observer.disconnect();
                        setTimeout(loadBatch, 100);
                    }
                });
                observer.observe(sentinel);
            }
        }

        loadBatch();
        document.getElementById("framesSection").style.display = "block";
        log(`关键帧已加载: ${data.count} 帧`);
    } catch (err) {
        log(`加载帧失败: ${err}`, true);
    }
}

function openFrameModal(vid, filename) {
    document.getElementById("frameModalImg").src = `/api/frame/${vid}/${filename}`;
    document.getElementById("frameModal").style.display = "flex";
}

function closeFrameModal() {
    document.getElementById("frameModal").style.display = "none";
}

// ── 帧图库查看/收起 ───────────────────────────────────

function toggleFramesView() {
    const grid = document.getElementById("framesGrid");
    const btn = document.getElementById("viewFramesBtn");
    const show = grid.style.display === "none";
    grid.style.display = show ? "" : "none";
    btn.textContent = show ? "收起关键帧" : "查看关键帧";
    btn.classList.toggle("active", show);
}

// ── 手动阶段 ──────────────────────────────────────────

async function runManualStage(stage) {
    if (!currentVid) { alert("请先完成自动提取"); return; }

    const btnMap = { synthesize: "btnSynthesize", script: "btnScript", edit: "btnEdit" };
    const statusMap = { synthesize: "statusSynthesize", script: "statusScript", edit: "statusEdit" };
    const nextMap = { synthesize: "btnScript", script: "btnEdit", edit: null };

    const btnId = btnMap[stage];
    const btn = document.getElementById(btnId);
    if (!btn || btn.disabled) return;

    btn.disabled = true;
    document.getElementById(statusMap[stage]).textContent = "运行中...";

    closeSSE();

    const encodedVid = encodeURIComponent(currentVid);

    let url = `/api/stage/${stage}?vid=${encodedVid}`;
    // edit 阶段：如果有自定义视频路径，传入
    if (stage === "edit" && editMode === "upload" && uploadedVideoPath) {
        url += `&custom_path=${encodeURIComponent(uploadedVideoPath)}`;
    } else if (stage === "edit" && editMode === "reference") {
        url += `&mode=reference`;
    }

    createSSE(url, (data) => {
        log(`[${data.step}] ${data.status}: ${data.detail}`, data.status === "failed");
    }, (data) => {
        log(`${stage} 完成`);
        document.getElementById(statusMap[stage]).textContent = "✓ 完成";
        btn.disabled = true;

        // 解锁下一步
        if (nextMap[stage]) {
            document.getElementById(nextMap[stage]).disabled = false;
        }

        // 显示下载
        updateDownloadLinks();
        document.getElementById("outputSection").style.display = "block";
        isProcessing = false;
    });
}

// ── 视频剪辑 ──────────────────────────────────────────

function toggleEditPanel() {
    const panel = document.getElementById("editPanel");
    panel.style.display = panel.style.display === "none" ? "block" : "none";
}

function selectEditMode(mode) {
    editMode = mode;
    document.getElementById("editOptionRef").classList.toggle("selected", mode === "reference");
    document.getElementById("editOptionUpload").classList.toggle("selected", mode === "upload");

    if (mode === "upload") {
        document.getElementById("uploadArea").style.display = "block";
        document.getElementById("btnStartEdit").style.display = uploadedVideoPath ? "block" : "none";
    } else {
        document.getElementById("uploadArea").style.display = "none";
        document.getElementById("btnStartEdit").style.display = "block";
    }

    log(`剪辑模式: ${mode === "reference" ? "参考视频" : "本地视频上传"}`);
}

async function onVideoSelected(input) {
    const file = input.files[0];
    if (!file) return;

    document.getElementById("uploadText").textContent = file.name;
    document.getElementById("uploadStatus").textContent = "上传中...";

    const formData = new FormData();
    formData.append("file", file);

    try {
        const resp = await fetch(`/api/upload/${encodeURIComponent(currentVid)}`, {
            method: "POST",
            body: formData,
        });
        const data = await resp.json();
        if (data.error) {
            document.getElementById("uploadStatus").textContent = `错误: ${data.error}`;
            return;
        }
        uploadedVideoPath = data.path;
        document.getElementById("uploadStatus").textContent =
            `✓ 已上传 (${(data.size / 1048576).toFixed(1)}MB)`;
        document.getElementById("btnStartEdit").style.display = "block";
        log(`视频已上传: ${data.filename}`);
    } catch (err) {
        document.getElementById("uploadStatus").textContent = `上传失败: ${err}`;
    }
}

async function startEdit() {
    if (!currentVid) return;

    if (editMode === "reference") {
        // 检查参考视频是否存在
        try {
            const resp = await fetch(`/api/reference/${currentVid}`);
            if (!resp.ok) {
                alert("参考视频不存在，请先确保下载步骤成功");
                return;
            }
        } catch (err) {
            alert("无法获取参考视频");
            return;
        }
    } else if (editMode === "upload" && !uploadedVideoPath) {
        alert("请先上传本地视频");
        return;
    }

    // 调用 edit 阶段
    await runManualStage("edit");
}

// ── 下载链接 ──────────────────────────────────────────

function updateDownloadLinks() {
    if (!currentVid) return;
    const vidParam = `?vid=${encodeURIComponent(currentVid)}`;
    document.getElementById("dlKnowledge").href = `/api/download/knowledge${vidParam}`;
    document.getElementById("dlScript").href = `/api/download/script${vidParam}`;
    document.getElementById("dlVoiceover").href = `/api/download/voiceover${vidParam}`;
}

// ── 键盘快捷键 ─────────────────────────────────────────

document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeFrameModal();
});
