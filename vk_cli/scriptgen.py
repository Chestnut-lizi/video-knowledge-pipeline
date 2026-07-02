"""脚本生成器 — 基于知识体系生成长视频口播脚本和分镜表（≥30分钟）."""
from pathlib import Path
from datetime import datetime, timezone, timedelta

from .config import SYNTHESIZED_DIR, SCRIPTS_DIR, LLM_API_BASE, LLM_API_KEY, LLM_MODEL

CST = timezone(timedelta(hours=8))

SCRIPT_SYSTEM_PROMPT = """你是一位教学视频导演兼编剧。请根据知识体系生成长视频的完整制作脚本。

## 核心要求
- 目标时长：{target_duration} 分钟
- 风格：{style}
- 受众：{audience}
- 每个知识点要拆分为可操作的录屏演示步骤
- 口播词必须是完整的句子，口播语气自然

## 输出格式（严格按此结构）

# 视频脚本：[主题]

## 总体结构
| 章节 | 主题 | 预估时长 | 核心内容 |
|------|------|----------|----------|

---

## 第一章：[章节名]（X 分钟）

### 分镜 1.1：[镜头名]（X 秒）
- **口播词**：【语气】逐字逐句的旁白文字...
- **录屏操作**：打开XX → 点击XX → 输入XX → 观察结果
- **画面描述**：全屏录屏 + 光标高亮 + 操作区域放大
- **重点字幕**：屏幕底部显示的关键文字
- **BGM/音效**：轻背景音乐 + 点击音效

### 分镜 1.2：...
(每个章节 5-10 个分镜)

---

## 完整口播稿
(去除标注的连续口播文字，方便录音师直接使用)

---

## 录屏清单
| 序号 | 章节 | 录屏内容 | 预计录制时长 | 需要的素材 |
|------|------|----------|-------------|-----------|

## 制作备注
- 总时长统计
- 转场建议
- 特效清单
"""


def generate_script(
    style: str = "轻松科普",
    audience: str = "零基础学习者",
    target_duration: int = 30,
    api_key: str = None,
    api_base: str = None,
    model: str = None,
) -> tuple[Path, Path]:
    """生成分镜脚本 + 口播稿，返回 (shot_script, voiceover) 路径."""
    from openai import OpenAI

    api_key = api_key or LLM_API_KEY
    api_base = api_base or LLM_API_BASE
    model = model or LLM_MODEL

    if not api_key:
        raise ValueError("请设置 LLM_API_KEY")

    framework_file = SYNTHESIZED_DIR / "knowledge_framework.md"
    if not framework_file.exists():
        raise ValueError("未找到 knowledge_framework.md，请先运行 synthesize")

    framework = framework_file.read_text(encoding="utf-8")
    prompt = SCRIPT_SYSTEM_PROMPT.format(
        style=style, audience=audience, target_duration=target_duration
    )

    # 长视频分两次调用：先生成结构大纲，再逐章细化
    client = OpenAI(api_key=api_key, base_url=api_base)

    print(f"  🤖 调用 {model} 生成 {target_duration} 分钟脚本...")
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"知识体系如下（目标 {target_duration} 分钟，请确保每个章节有足够多的分镜细节）：\n\n{framework}"},
        ],
        temperature=0.5,
        max_tokens=32000,
    )

    content = response.choices[0].message.content

    shot_path = SCRIPTS_DIR / "shot_script.md"
    shot_path.write_text(content, encoding="utf-8")

    # 提取纯口播稿
    voiceover = _extract_voiceover(content)
    vo_path = SCRIPTS_DIR / "voiceover_full.txt"
    vo_path.write_text(voiceover, encoding="utf-8")

    print(f"  ✅ → shot_script.md + voiceover_full.txt")
    return shot_path, vo_path


def _extract_voiceover(script_md: str) -> str:
    """从脚本 Markdown 中提取「完整口播稿」部分."""
    lines = []
    capture = False
    for line in script_md.splitlines():
        if "## 完整口播稿" in line:
            capture = True
            continue
        if capture and line.startswith("##"):
            break
        if capture and line.strip():
            clean = line.replace("**", "").replace("*", "")
            lines.append(clean.strip())
    return "\n\n".join(lines) if lines else script_md


def generate_script_chapter_by_chapter(
    style: str = "轻松科普",
    audience: str = "零基础学习者",
    api_key: str = None,
    api_base: str = None,
    model: str = None,
) -> tuple[Path, Path]:
    """逐章生成分镜脚本 + 口播稿，确保覆盖所有知识点."""
    from openai import OpenAI

    api_key = api_key or LLM_API_KEY
    api_base = api_base or LLM_API_BASE
    model = model or LLM_MODEL

    if not api_key:
        raise ValueError("请设置 LLM_API_KEY")

    framework_file = SYNTHESIZED_DIR / "knowledge_framework.md"
    if not framework_file.exists():
        raise ValueError("未找到 knowledge_framework.md，请先运行 synthesize")

    framework = framework_file.read_text(encoding="utf-8")

    # 先让LLM生成章节结构
    outline_prompt = f"""你是一位教学视频导演。请分析以下知识体系，为每个章节生成视频分镜脚本。

## 核心要求
- 风格：{style}
- 受众：{audience}
- **时长由内容决定**，不设限制，覆盖全部知识点
- 每个知识点独立成镜，确保不遗漏
- 口播词逐字逐句，语气自然
- 操作步骤完整可执行

## 输出格式

# 视频脚本：[主题名]

## 分镜表
| 章节 | 镜头 | 时长(s) | 口播词 | 语气 | 画面描述 | 重点字幕 |
|------|------|---------|--------|------|----------|----------|

## 完整口播稿
(去除标注的连续口播文字)

## 制作备注
- 总时长统计
- BGM/特效建议
"""

    client = OpenAI(api_key=api_key, base_url=api_base)
    
    # 只送前20000字符，后面分片送
    framework_chunk = framework[:20000]
    
    print(f"  🤖 调用 {model} 生成脚本（内容自适应时长）...")
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": outline_prompt},
            {"role": "user", "content": f"知识体系（请为每个知识点生成分镜，不要遗漏任何内容）：\n\n{framework_chunk}"},
        ],
        temperature=0.5,
        max_tokens=16000,
    )

    content = response.choices[0].message.content
    
    # 如果框架还有剩余，补充生成
    if len(framework) > 20000:
        remaining = framework[20000:]
        print(f"  📝 补充剩余 {len(remaining)} 字符...")
        resp2 = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "请在前面的脚本基础上，继续为以下知识框架生成分镜。格式一致。"},
                {"role": "user", "content": f"前面的脚本：\n{content[-2000:]}\n\n继续为以下知识点生成分镜：\n\n{remaining}"},
            ],
            temperature=0.5,
            max_tokens=16000,
        )
        content += "\n\n" + resp2.choices[0].message.content

    shot_path = SCRIPTS_DIR / "shot_script.md"
    shot_path.write_text(content, encoding="utf-8")

    voiceover = _extract_voiceover(content)
    vo_path = SCRIPTS_DIR / "voiceover_full.txt"
    vo_path.write_text(voiceover, encoding="utf-8")

    print(f"  ✅ → shot_script.md + voiceover_full.txt")
    return shot_path, vo_path
