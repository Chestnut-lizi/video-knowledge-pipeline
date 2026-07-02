"""知识融合引擎 — 调用 LLM 将多源知识点合成为统一框架."""
import json
from pathlib import Path
from datetime import datetime, timezone, timedelta

from .config import EXTRACTED_DIR, SYNTHESIZED_DIR, LLM_API_BASE, LLM_API_KEY, LLM_MODEL

CST = timezone(timedelta(hours=8))

SYNTHESIS_SYSTEM_PROMPT = """你是一位知识体系架构师。请将多个视频教程的知识点深度融合为一个系统化、逻辑完整的知识体系。

## 领域知识锚点（必须遵守）
- Codex：AI 编程助手，支持代码生成、项目管理、MCP 集成
- MCP = Model Context Protocol（模型上下文协议），**禁止**释为其他含义
- Skills：Codex 自定义能力扩展模块
- 计划模式：自动任务分解执行
- 云端运行：远程服务器代码执行
- 记忆系统：跨会话上下文保存

## 数据质量分级
- **[transcription]**：真实逐字稿提取，事实可靠，可全文引用
- **[metadata_only]**：仅标题/简介，标注「⚠ 待验证」，不展开细节

## 深度融合要求
1. **交叉补缺**：A 来源讲了 X 的安装，B 讲了 X 的使用 → 合并为完整流程
2. **冲突发现**：不同来源对同一概念有不同说法 → 列出差异表
3. **系统化组织**：不是罗列知识点，而是构建从零到精通的学习体系
4. **操作路径完整**：每个功能点要有「为什么用 → 怎么操作 → 注意事项」三要素
5. **出处标注**：每个知识块标注 [作者@平台 + 时间戳]，transcription 来源引用原文关键句

输出格式：
# [主题] 完整知识体系
> 总览：N 个来源，M 个 transcription + K 个 metadata_only
> 目标：系统化学习路径，从入门到精通

## 第X章：[章节名]（预估学习 X 分钟）
### X.1 [知识点]
**为什么需要**：一句话动机
**操作步骤**：
1. 步骤...（[作者@平台]）
2. ...
**关键细节**（来自逐字稿）：
> 原文引用（[作者@平台, 时间戳]）
**不同来源对比**：
| 来源 | 讲法差异 |
|------|----------|
**常见误区**：

（每章重复上述结构）

## 附录
### 来源速查表
| # | 平台 | 作者 | 标题 | 质量 | 时长 |
|---|------|------|------|------|------|

### 知识点交叉引用矩阵
| 知识点 | 来源A | 来源B | 来源C | 覆盖度 |
|--------|-------|-------|-------|--------|
"""


def load_extracted() -> list[dict]:
    """加载 output/extracted/ 下所有知识 JSON（含 parsed_knowledge + 旧 knowledge）."""
    all_k = []
    patterns = ["*_parsed_knowledge.json", "*_knowledge.json"]
    seen_ids = set()
    for pat in patterns:
        for f in sorted(EXTRACTED_DIR.glob(pat)):
            try:
                k = json.loads(f.read_text(encoding="utf-8"))
                vid = k.get("video_id") or k.get("source", {}).get("video_id", f.stem)
                if vid in seen_ids:
                    continue  # parsed_knowledge 优先，跳过旧的 knowledge
                seen_ids.add(vid)
                k["_filename"] = f.name
                all_k.append(k)
            except Exception as e:
                print(f"  ⚠ 跳过 {f.name}: {e}")
    return all_k


def build_input(knowledge_list: list[dict]) -> str:
    """将知识列表拼接为 LLM 输入文本，含质量标注."""
    parts = []
    for i, k in enumerate(knowledge_list):
        src = k.get("source", {})
        level = k.get("extraction_metadata", {}).get("extraction_level",
                  "transcription" if k.get("source_type") == "transcription" else "unknown")
        file_name = k.get("_filename", "")

        if level == "transcription":
            quality_tag = "[transcription - 逐字稿提取，可全文引用]"
        elif level == "metadata_only":
            quality_tag = "[metadata_only - 仅标题，⚠不展开细节]"
        else:
            quality_tag = "[unknown]"

        title = src.get('title') or k.get('topic_summary', '未知')
        parts.append(f"### 来源{i+1}：{title} {quality_tag}")
        parts.append(f"平台：{src.get('platform', 'N/A')} | 作者：{src.get('author', '未知')}")

        # 逐字稿来源：输出前几个知识点示例，并告知完整数量
        kps = k.get("knowledge_points", [])
        if level == "transcription" and len(kps) > 30:
            parts.append(f"知识点总数：{len(kps)}（以下为前 30 条摘要）")
            for kp in kps[:30]:
                ts = f"[{kp.get('timestamp_start',0):.0f}s]" if kp.get('timestamp_start') else ""
                parts.append(f"- {ts} **{kp['title']}**：{kp.get('content', '')[:500]}")
                if kp.get('key_operations'):
                    parts.append(f"  操作：{' → '.join(kp['key_operations'][:5])}")
                if kp.get('screen_actions'):
                    parts.append(f"  画面：{'，'.join(kp['screen_actions'][:5])}")
            parts.append(f"... 还有 {len(kps)-30} 条知识点")
        else:
            for kp in kps:
                parts.append(f"- **{kp['title']}**：{kp.get('content', '')[:500]}")
                if kp.get('key_operations'):
                    parts.append(f"  操作：{' → '.join(kp['key_operations'][:5])}")

        if src.get("description"):
            parts.append(f"简介：{src['description'][:300]}")
        if k.get("quality_note"):
            parts.append(f"质量备注：{k['quality_note'][:150]}")
        parts.append("")
    return "\n".join(parts)


def synthesize(
    api_key: str = None,
    api_base: str = None,
    model: str = None,
) -> Path:
    """运行融合，返回 knowledge_framework.md 路径."""
    from openai import OpenAI

    api_key = api_key or LLM_API_KEY
    api_base = api_base or LLM_API_BASE
    model = model or LLM_MODEL

    if not api_key:
        raise ValueError("请设置 LLM_API_KEY 环境变量或在 .env 中配置")

    knowledge_list = load_extracted()
    if not knowledge_list:
        raise ValueError("output/extracted/ 下没有知识点文件，请先运行 extract")

    total_kp = sum(len(k.get("knowledge_points", [])) for k in knowledge_list)
    print(f"  📊 {len(knowledge_list)} 个来源  ·  {total_kp} 个知识点")

    knowledge_text = build_input(knowledge_list)
    client = OpenAI(api_key=api_key, base_url=api_base)

    print(f"  🤖 调用 {model} 融合中...")
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYNTHESIS_SYSTEM_PROMPT},
            {"role": "user", "content": f"请融合以下知识点：\n\n{knowledge_text}"},
        ],
        temperature=0.3,
        max_tokens=32000,
    )

    framework = response.choices[0].message.content

    # 写入文件
    filepath = SYNTHESIZED_DIR / "knowledge_framework.md"
    filepath.write_text(framework, encoding="utf-8")

    print(f"  ✅ → {filepath.name}")
    return filepath
