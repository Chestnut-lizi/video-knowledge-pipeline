#!/usr/bin/env python3
"""知识整理器：拼接→分段→去重→择优→形成完整知识体系.

核心逻辑：不用 LLM，纯程序化分组去重，确保不遗漏。
"""

import json
import re
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path

INPUT = Path("output/extracted/_all_knowledge_complete.json")
OUTPUT = Path("output/synthesized/knowledge_framework.md")

# ── 精细分类体系 ──
# 每个分类的关键词，按优先级排列，匹配title或content
CATEGORY_TREE = [
    # ── 安装与准备 ──
    ("安装准备与下载", [
        "安装准备", "下载", "安装包", "官网", "前置软件",
        "Gate Note", "Git", "VSCode", "Python", "Node",
        "系统要求", "操作系统", "Windows", "Mac",
        "安装步骤", "安装过程"
    ]),
    ("登录与激活", [
        "登录", "账号", "激活", "注册", "API", "key",
        "ChatGPT", "GPT账号", "OpenAI"
    ]),
    # ── 初始设置 ──
    ("工作类型设置", [
        "工作类型", "工作场景", "编程", "日常", "选择模式"
    ]),
    ("权限与安全配置", [
        "权限", "安全", "沙箱", "审批", "完全访问",
        "自动审查", "请求批准", "Sculete", "提权",
        "文件修改", "风险提示", "权限模式"
    ]),
    ("记忆与个性化", [
        "记忆", "长期记忆", "自动记忆", "AIM", "AZM",
        "偏好", "习惯", "越用越懂"
    ]),
    # ── 界面与基础操作 ──
    ("界面布局与导航", [
        "界面", "三栏", "布局", "导航", "任务列表",
        "对话窗口", "多功能区", "状态图标", "旋转",
        "左侧", "中间", "右侧"
    ]),
    ("项目创建与管理", [
        "项目", "创建项目", "新建", "文件夹", "管理",
        "多任务", "并行", "项目切换"
    ]),
    ("对话与指令基础", [
        "对话", "指令", "输入", "提问", "提示词",
        "@", "引用", "斜杠命令", "斜杠"
    ]),
    # ── Codex 核心功能 ──
    ("Git与版本控制", [
        "Git", "版本控制", "初始化", "提交", "commit",
        "分支", "branch", "仓库", "推送", "push"
    ]),
    ("文件与终端操作", [
        "文件", "终端", "命令行", "命令", "读写",
        "创建文件", "编辑", "Vim", "shell", "cmd"
    ]),
    ("计划模式", [
        "计划", "Plan", "任务分解", "自动执行", "步骤"
    ]),
    ("浏览器与网页操作", [
        "浏览器", "网页", "搜索", "网络", "browser",
        "浏览", "联网", "抓取", "网站"
    ]),
    # ── 能力扩展 ──
    ("插件系统", [
        "插件", "$", "安装插件", "差价", "差件", "plugin",
        "市场", "商店", "扩展"
    ]),
    ("Skills技能", [
        "Skill", "技能", "能力", "邪告", "指令", "下拉",
        "已安装", "创建"
    ]),
    ("MCP集成与模型切换", [
        "MCP", "模型", "CCSwitch", "DeepSeek", "大模型",
        "API", "切换", "接入", "国产", "本地路由",
        "Superbase", "后端"
    ]),
    # ── 高级工作流 ──
    ("自动化与定时任务", [
        "自动化", "定时", "周期", "规则", "自动执行",
        "调度", "重复", "每周", "每天"
    ]),
    ("部署与发布", [
        "部署", "Netlify", "发布", "网站", "上线",
        "托管", "域名"
    ]),
    ("多设备与协作", [
        "多设备", "手机", "协作", "同步", "远程",
        "连接", "桌面端", "APP"
    ]),
    ("AI管理理念", [
        "管理", "理念", "角色", "CTO", "产品经理",
        "程序员", "阶段", "思维方式"
    ]),
]

# ── 强制规范词替换 ──
NORMALIZE_MAP = {
    "扣胆死": "Codex", "扣袋子": "Codex", "扣脸X": "Codex",
    "扣带": "Codex", "口袋子": "Codex", "Codax": "Codex",
    "codax": "Codex",
    "Gate Note-S": "Git", "Gate Note": "Git",
    "差值": "插件", "差件": "插件", "差价": "插件",
    "插剑": "插件", "插键": "插件",
    "司废": "Skills", "邪告": "斜杠命令",
    "Sculete": "sudo提权",
    "留蓝气控制": "浏览器控制",
    "Superbase AMCP": "Supabase MCP",
    "Netrify": "Netlify",
    "AIM": "AGENTS.md",
    "AZM": "CLAUDE.md",
    "口胆": "Codex",
}


def normalize(text: str) -> str:
    for k, v in NORMALIZE_MAP.items():
        text = text.replace(k, v)
    return text


def text_similarity(a: str, b: str) -> float:
    """计算两个文本的相似度."""
    return SequenceMatcher(None, a.lower(), b.lower()).ratio()


def classify_kp(kp: dict) -> list[str]:
    """为知识点分配分类."""
    title = (kp.get("title") or "").lower()
    content = (kp.get("content") or "").lower()
    combined = title + " " + content
    matches = []
    for cat_name, keywords in CATEGORY_TREE:
        score = 0
        for kw in keywords:
            kw_lower = kw.lower()
            if kw_lower in title:
                score += 3
            elif kw_lower in combined:
                score += 1
        if score > 0:
            matches.append((cat_name, score))
    matches.sort(key=lambda x: -x[1])
    return [m[0] for m in matches[:3]]  # 取前3个匹配分类


def dedup_in_group(kps: list[dict]) -> list[dict]:
    """在同一组内去重，保留内容更丰富的."""
    if len(kps) <= 1:
        return kps
    kept = []
    removed = set()
    for i, kp in enumerate(kps):
        if i in removed:
            continue
        ti = normalize(kp.get("title", ""))
        ci = normalize(kp.get("content", ""))
        for j in range(i + 1, len(kps)):
            if j in removed:
                continue
            tj = normalize(kps[j].get("title", ""))
            cj = normalize(kps[j].get("content", ""))
            title_sim = text_similarity(ti, tj)
            content_sim = text_similarity(ci[:200], cj[:200])
            if title_sim > 0.7 or content_sim > 0.6:
                # 保留内容更长的
                if len(ci) >= len(cj):
                    removed.add(j)
                else:
                    removed.add(i)
                    break
        if i not in removed:
            kept.append(kp)
    return kept


def main():
    data = json.loads(INPUT.read_text(encoding="utf-8"))
    all_kps = data["knowledge_points"]

    # ── 第1步：分类 ──
    categorized = defaultdict(list)
    for kp in all_kps:
        cats = classify_kp(kp)
        if cats:
            primary = cats[0]
            kp["_primary_cat"] = primary
            kp["_all_cats"] = cats
            categorized[primary].append(kp)
        else:
            categorized["其他"].append(kp)

    # ── 第2步：组内去重 ──
    total_before = sum(len(v) for v in categorized.values())
    for cat_name in categorized:
        categorized[cat_name] = dedup_in_group(categorized[cat_name])
    total_after = sum(len(v) for v in categorized.values())

    # ── 第3步：排序 ──
    cat_order = [c[0] for c in CATEGORY_TREE] + ["其他"]
    sorted_cats = []
    for cat_name in cat_order:
        if cat_name in categorized:
            kps = categorized[cat_name]
            # 组内按时长排序
            kps.sort(key=lambda k: k.get("timestamp_start", 0))
            sorted_cats.append((cat_name, kps))

    # ── 第4步：构建知识体系markdown ──
    chapter_num = 0
    lines = []
    lines.append("# Codex 完整知识体系（全量·去重·系统化）")
    lines.append(f"> 来源：7个视频 | 总知识点：{total_before} | 去重后：{total_after}")
    lines.append(f"> 生成方式：拼接 → 精细分类 → 语义去重 → 时序排序")
    lines.append("")

    chapter_groups = {
        "安装准备与下载": "安装与准备",
        "登录与激活": "安装与准备",
        "工作类型设置": "初始配置与个性化",
        "权限与安全配置": "初始配置与个性化",
        "记忆与个性化": "初始配置与个性化",
        "界面布局与导航": "核心界面与基础操作",
        "项目创建与管理": "核心界面与基础操作",
        "对话与指令基础": "核心界面与基础操作",
        "Git与版本控制": "Codex 核心功能",
        "文件与终端操作": "Codex 核心功能",
        "计划模式": "Codex 核心功能",
        "浏览器与网页操作": "Codex 核心功能",
        "插件系统": "能力扩展与集成",
        "Skills技能": "能力扩展与集成",
        "MCP集成与模型切换": "能力扩展与集成",
        "自动化与定时任务": "高级工作流",
        "部署与发布": "高级工作流",
        "多设备与协作": "高级工作流",
        "AI管理理念": "高级工作流",
        "其他": "附录",
    }

    current_chapter = None
    chapter_desc = {
        "安装与准备": "从零开始，环境搭建与账号激活",
        "初始配置与个性化": "让 Codex 适配你的工作习惯",
        "核心界面与基础操作": "掌握界面布局与日常操作",
        "Codex 核心功能": "深入理解 Codex 的核心能力",
        "能力扩展与集成": "通过插件/Skills/MCP 扩展边界",
        "高级工作流": "自动化、部署与协作",
        "附录": "补充知识与参考",
    }

    for cat_name, kps in sorted_cats:
        chapter = chapter_groups.get(cat_name, "附录")
        if chapter != current_chapter:
            chapter_num += 1
            current_chapter = chapter
            desc = chapter_desc.get(chapter, "")
            lines.append(f"\n## 第{chapter_num}章：{chapter}（{desc}）")
            lines.append("")

        lines.append(f"### {cat_name}")
        lines.append("")

        for kp in kps:
            title = normalize(kp.get("title", ""))
            content = normalize(kp.get("content", ""))
            ts = kp.get("timestamp_start", 0)
            ts_end = kp.get("timestamp_end", 0)
            source = kp.get("_source_file", "").replace("_parsed_knowledge.json", "")
            platform = kp.get("_source_platform", "N/A")

            lines.append(f"#### {title}")
            lines.append(f"> 📍 时间：{ts:.0f}s-{ts_end:.0f}s | 来源：{source} ({platform})")
            lines.append("")
            lines.append(f"{content}")
            lines.append("")

            if kp.get("key_operations"):
                ops = [normalize(o) for o in kp["key_operations"]]
                lines.append(f"**操作步骤**：{' → '.join(ops)}")
                lines.append("")

            if kp.get("key_points"):
                for pt in kp["key_points"]:
                    lines.append(f"- {normalize(pt)}")
                lines.append("")

            if kp.get("screen_actions"):
                actions = [normalize(a) for a in kp["screen_actions"]]
                lines.append(f"**画面指引**：{'，'.join(actions)}")
                lines.append("")

    # ── 写入 ──
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(lines), encoding="utf-8")

    # ── 统计 ──
    print(f"✅ 知识体系已生成：{OUTPUT}")
    print(f"   分类前：{total_before} KPs")
    print(f"   去重后：{total_after} KPs")
    print(f"   章节数：{chapter_num}")
    print(f"   总字符：{sum(len(l) for l in lines)}")
    for chapter, desc in chapter_desc.items():
        count = sum(len(v) for c, v in sorted_cats if chapter_groups.get(c) == chapter)
        if count:
            print(f"   {chapter}：{count} KPs")


if __name__ == "__main__":
    main()
