#!/usr/bin/env python3
"""程序化脚本生成器 — 从完整知识框架直接生成分镜和口播，不依赖LLM截断."""

import re
from pathlib import Path

FRAMEWORK = Path("output/synthesized/knowledge_framework.md")
SCRIPT_OUT = Path("output/scripts/shot_script.md")
VOICEOVER_OUT = Path("output/scripts/voiceover_full.txt")


def content_to_voiceover(content: str) -> str:
    """将知识点内容转成口播语气."""
    # 去除时间戳格式标记
    clean = re.sub(r'\[\d+s\]', '', content)
    clean = re.sub(r'\[\d+s-\d+s\]', '', clean)
    # 去除操作路径标记
    clean = clean.replace('→', '然后')
    # 修复ASR错误词
    fixes = {
        '扣胆死': 'Codex', '扣袋子': 'Codex', '扣脸X': 'Codex',
        '口袋子': 'Codex', 'Codax': 'Codex',
        'Gate Note-S': 'Git',
        '差价': '插件', '差件': '插件', '插剑': '插件', '插键': '插件',
        '司废': 'Skills', '邪告': '斜杠命令',
        'Sculete': 'sudo提权',
        '留蓝气控制': '浏览器控制',
        'Superbase AMCP': 'Supabase MCP',
        'Netrify': 'Netlify', 'netlify': 'Netlify',
    }
    for k, v in fixes.items():
        clean = clean.replace(k, v)
    return clean.strip()


def estimate_duration(text: str) -> int:
    """根据文本长度估算朗读时长（秒），约4字/秒."""
    chars = len(re.sub(r'\s', '', text))
    return max(8, chars // 4)


def main():
    framework_text = FRAMEWORK.read_text(encoding="utf-8")

    # 解析框架中的知识条目
    # 格式: #### 标题\n> 📍 时间...\n\n内容\n\n**操作步骤**...
    # 边界：下一个 #### 或 ### 或 ## 或文件末尾
    kp_pattern = r'#### (.+?)\n> 📍 (.+?)\n\n(.+?)(?=\n\n#### |\n\n### |\n\n## |$)'

    knowledge_items = []
    for m in re.finditer(kp_pattern, framework_text, re.DOTALL):
        title = m.group(1).strip()
        meta = m.group(2).strip()
        content_block = m.group(3).strip()

        # 提取时间信息
        time_match = re.search(r'时间[：:](\d+\.?\d*)s', meta)
        source_match = re.search(r'来源[：:](.+?)\s*\(', meta)
        start_time = float(time_match.group(1)) if time_match else 0
        source = source_match.group(1) if source_match else ''

        # 分离纯内容（去掉操作步骤和画面指引标记行，但保留正文列表）
        pure_content = re.sub(r'\*\*操作步骤\*\*[：:].*', '', content_block)
        pure_content = re.sub(r'\*\*画面指引\*\*[：:].*', '', pure_content)
        pure_content = re.sub(r'\*\*(操作步骤|画面指引|关键细节|常见误区)\*\*.*', '', pure_content, flags=re.DOTALL)
        # 只移除以特定模式开头的列表行，保留正文中的列表
        pure_content = re.sub(r'\n(操作步骤|画面指引)[：:].*', '', pure_content)
        pure_content = re.sub(r'\n\*\*.*\*\*[：:].*', '', pure_content)
        pure_content = pure_content.strip()

        voiceover_text = content_to_voiceover(pure_content)

        knowledge_items.append({
            'title': title,
            'source': source,
            'start_time': start_time,
            'content': voiceover_text,
            'duration': estimate_duration(voiceover_text),
        })

    # 按章节分组
    chapters = []
    current_chapter = None
    for line in framework_text.splitlines():
        chapter_match = re.match(r'^## 第(\d+)章[：:](.+?)（(.+?)）', line)
        if chapter_match:
            current_chapter = {
                'num': chapter_match.group(1),
                'name': chapter_match.group(2).strip(),
                'desc': chapter_match.group(3).strip(),
                'items': []
            }
            chapters.append(current_chapter)

    # 将知识条目分配到章节（通过匹配 header 位置）
    chapter_boundaries = []
    for m in re.finditer(r'^## (第\d+章|附录)', framework_text, re.MULTILINE):
        chapter_boundaries.append((m.start(), m.group(0)))

    for item in knowledge_items:
        # 找到所属章节 — 用正则定位(避免 find 匹配到正文中的标题)
        item_pos = -1
        pat = re.escape(item['title'])
        item_match = re.search(pat, framework_text)
        if item_match:
            item_pos = item_match.start()

        assigned = False
        for i, (pos, cline) in enumerate(chapter_boundaries):
            next_pos = chapter_boundaries[i+1][0] if i+1 < len(chapter_boundaries) else len(framework_text)
            if pos <= item_pos < next_pos and i < len(chapters):
                chapters[i]['items'].append(item)
                assigned = True
                break
        if not assigned and chapters:
            chapters[-1]['items'].append(item)

    # ── 生成脚本 ──
    total_duration = sum(item['duration'] for item in knowledge_items)
    total_min = total_duration // 60
    total_sec = total_duration % 60

    lines = []
    lines.append("# Codex 零基础到精通 — 完整教学视频脚本")
    lines.append(f"> 知识点：{len(knowledge_items)} 个 | 预估总时长：{total_min}分{total_sec}秒")
    lines.append(f"> 来源：7个视频逐字稿 | 覆盖：安装→配置→核心→扩展→高级")
    lines.append("")

    # 章节概览
    lines.append("## 章节概览")
    lines.append("| 章节 | 内容 | 镜头数 | 预估时长 |")
    lines.append("|------|------|--------|----------|")
    for ch in chapters:
        ch_dur = sum(i['duration'] for i in ch['items'])
        lines.append(f"| 第{ch['num']}章：{ch['name']} | {ch['desc']} | {len(ch['items'])} | {ch_dur}s |")
    lines.append("")

    # 分镜表
    lines.append("## 分镜表")
    lines.append("| 镜头 | 章节 | 时长(s) | 口播词 | 语气 | 画面描述 | 重点字幕 |")
    lines.append("|------|------|---------|--------|------|----------|----------|")

    shot_num = 0
    all_voiceover = []

    tone_map = {
        "安装": "【指导】", "下载": "【指导】", "设置": "【讲解】", "配置": "【讲解】",
        "登录": "【指导】", "界面": "【讲解】", "项目": "【讲解】", "权限": "【提醒】",
        "安全": "【强调】", "沙箱": "【强调】", "记忆": "【轻松】", "插件": "【兴奋】",
        "Skill": "【指导】", "MCP": "【专业】", "模型": "【专业】", "自动化": "【实用】",
        "部署": "【实用】", "Git": "【指导】",
    }

    for ch in chapters:
        for item in ch['items']:
            shot_num += 1
            dur = item['duration']
            # 确定语气
            tone = "【讲解】"
            for kw, t in tone_map.items():
                if kw in item['title'] or kw in item['content']:
                    tone = t
                    break

            # 截取口播词（最多120字，过长则截断）
            vo_short = item['content'][:120]
            if len(item['content']) > 120:
                vo_short += "..."

            # 生成重点字幕（取标题或首句）
            subtitle = item['title'][:20]

            # 画面描述
            screen = f"录屏/图示：{item['title']}"
            if "安装" in item['title'] or "下载" in item['title']:
                screen = f"官网下载页面录屏 + 安装进度动画"
            elif "设置" in item['title'] or "配置" in item['title']:
                screen = f"设置界面录屏 + 关键项高亮"
            elif "界面" in item['title'] or "布局" in item['title']:
                screen = f"Codex界面全景 + 区域标注"
            elif "项目" in item['title']:
                screen = f"项目管理界面录屏 + 操作演示"
            elif "权限" in item['title'] or "安全" in item['title']:
                screen = f"权限设置面板 + 警告提示动效"
            elif "插件" in item['title']:
                screen = f"插件市场浏览 + $符号输入演示"
            elif "Skill" in item['title']:
                screen = f"Skills面板 + 下拉选择演示"
            elif "Git" in item['title']:
                screen = f"终端录屏 + Git命令演示"

            lines.append(f"| {shot_num} | 第{ch['num']}章 | {dur} | {vo_short} | {tone} | {screen} | {subtitle} |")

            # 积累完整口播
            all_voiceover.append(f"【{ch['name']}】{item['content']}")

    lines.append("")

    # 完整口播稿
    lines.append("## 完整口播稿")
    lines.append("")
    for i, vo in enumerate(all_voiceover):
        lines.append(vo)
        lines.append("")

    # 制作备注
    lines.append("## 制作备注")
    lines.append(f"- 总时长：{total_min}分{total_sec}秒（{total_duration}秒）")
    lines.append(f"- 镜头总数：{shot_num} 个")
    lines.append(f"- 覆盖章节：{len(chapters)} 章")
    lines.append("- BGM 建议：轻快的电子背景音乐，120BPM左右")
    lines.append("- 特效建议：")
    lines.append("  - 安装步骤使用进度条动画 + 鼠标高亮")
    lines.append("  - 界面讲解使用区域放大/高亮标注")
    lines.append("  - 权限设置使用红色警告脉冲效果")
    lines.append("  - 插件安装使用$符号弹出特效")
    lines.append("- 录屏清单：")
    lines.append("  - Codex官网下载页面")
    lines.append("  - Codex完整界面操作（三栏布局）")
    lines.append("  - 项目管理/创建流程")
    lines.append("  - 权限设置面板")
    lines.append("  - 插件市场浏览与安装")
    lines.append("  - Skills面板与斜杠命令")
    lines.append("  - Git操作终端")
    lines.append("  - Netlify部署流程")
    lines.append("  - CCSwitch模型切换界面")
    lines.append("")

    # 写入文件
    SCRIPT_OUT.parent.mkdir(parents=True, exist_ok=True)
    SCRIPT_OUT.write_text("\n".join(lines), encoding="utf-8")

    # 单独提取口播稿
    vo_lines = [l for l in lines if l.startswith("【")]
    VOICEOVER_OUT.write_text("\n\n".join(vo_lines), encoding="utf-8")

    print(f"✅ 分镜脚本: {SCRIPT_OUT}")
    print(f"   镜头数: {shot_num}")
    print(f"   总时长: {total_min}分{total_sec}秒")
    print(f"   章节数: {len(chapters)}")
    print(f"✅ 口播稿:  {VOICEOVER_OUT}")
    print(f"   口播段数: {len(all_voiceover)}")


if __name__ == "__main__":
    main()
