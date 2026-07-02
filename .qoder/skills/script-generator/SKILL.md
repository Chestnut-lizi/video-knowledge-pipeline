---
name: script-generator
description: Generate professional voiceover scripts and shot lists from knowledge frameworks. Produces word-by-word scripts with emotional tone markers, pause indicators, estimated timing, and shot-by-shot breakdowns with screen content descriptions. Use when converting a knowledge framework into a video production script.
---

# Script Generator

将知识框架转化为专业的视频口播脚本和分镜表。

## 输入

`<workspace>/output/synthesized/knowledge_framework.md` — 知识框架 Markdown

可选输入：
- 目标视频时长（默认 15 分钟）
- 口播风格（"学术严谨" / "轻松科普" / "实战教学"）
- 目标受众（"初学者" / "进阶学习者" / "从业者"）

## 输出

### 主要输出：分镜脚本表

`<workspace>/output/scripts/shot_script.md`

```markdown
# [视频标题]

> 预计总时长：15 分 30 秒
> 风格：轻松科普
> 目标受众：初学者
> 生成时间：YYYY-MM-DD HH:MM

---

## 开场白（0:00 - 0:45）

| 项目 | 内容 |
|------|------|
| **时长** | 45 秒 |
| **口播词** | 大家好，今天我们来聊一个...（完整口播文本） |
| **语气标注** | 🎯 开场热情，语速中等偏快 |
| **画面描述** | 标题卡片 + 快速切换的知识点预览画面 |
| **重点标注** | ⭐ 必须点明"看完能学会什么" |
| **BGM** | 轻快电子乐，音量 30% |

---

## 章节一：xxx 基础概念（0:45 - 5:20）

### 镜头 1-1：xxx 是什么（0:45 - 2:10）

| 项目 | 内容 |
|------|------|
| **时长** | 1 分 25 秒 |
| **口播词** | [逐字口播稿，包含停顿标记 `//` 和重音标记 `**`] |
| **语气标注** | 📖 讲解式，语速中等，关键概念处放慢 |
| **画面描述** | 屏幕录屏：打开 IDE/工具，逐步演示概念 |
| **重点标注** | ⭐ 此处为全片第一个核心概念 |
| **画面切换点** | 00:58 切到代码演示 / 02:00 切回人物口播 |
| **字幕强调** | "核心概念" 用高亮色标注 |

### 镜头 1-2：xxx 的实际应用（2:10 - 3:45）
...

### 镜头 1-3：常见误区（3:45 - 5:20）
...

---

## 章节二：xxx 进阶技巧（5:20 - 12:00）
...

---

## 结尾总结（12:00 - 15:30）

| 项目 | 内容 |
|------|------|
| **时长** | 3 分 30 秒 |
| **口播词** | 回顾一下今天的内容... |
| **语气标注** | 🎬 总结有力，号召行动 |
| **画面描述** | 知识点回顾卡片 + 下期预告 |
| **CTA** | "点赞关注，下期见！" |
```

### 辅助输出

`<workspace>/output/scripts/voiceover_full.txt` — 纯口播文本（用于提词器）

`<workspace>/output/scripts/shot_script.json` — 结构化分镜数据（供 video-editor 消费）

```json
{
  "video_title": "...",
  "total_duration_seconds": 930,
  "style": "轻松科普",
  "audience": "初学者",
  "shots": [
    {
      "id": "shot_001",
      "type": "opening | chapter_intro | content | demo | summary | closing",
      "title": "镜头标题",
      "start_time": "00:00:00",
      "duration_seconds": 45,
      "voiceover": "完整口播词...",
      "tone": "热情",
      "pace": "medium-fast",
      "screen_description": "标题卡片 + 知识点预览",
      "emphasis": "⭐ 必须点明学会什么",
      "bgm_volume": 0.3,
      "transition": "fade_in",
      "subtitles": [
        {"text": "字幕1", "start": 0.0, "end": 2.5, "highlight": false},
        {"text": "字幕2", "start": 2.5, "end": 5.0, "highlight": true}
      ]
    }
  ]
}
```

## 工作流

### 步骤 1：分析知识框架

解析 `knowledge_framework.md`，提取：
- 章节层级结构
- 每个知识点的内容、难度、预估时长
- 素材来源引用

计算各章节建议时长分配：
- 总目标时长 15 分钟
- 开场白：5%（~45秒）
- 结尾：15-20%（~3分钟）
- 主体内容：75-80% 按知识点数量/重要性加权分配

### 步骤 2：生成口播稿（LLM）

对每个知识卡片，调用 LLM 生成口播稿：

```
你是一位资深视频内容创作者，擅长将枯燥的知识转化为引人入胜的口播内容。

【知识内容】
{knowledge_card_content}

【口播风格要求】
- 风格：{style}
- 受众：{audience}
- 用口语化表达，避免书面语
- 适当使用"我们"拉近距离
- 关键概念处放慢、加重语气（用 ** 标注）
- 需要停顿思考的地方用 // 标注
- 预估口播时长：{estimated_duration}

请生成逐字口播稿，并标注语气和停顿。
```

### 步骤 3：设计画面内容

对应每个口播段落，设计画面内容：

```
基于以下口播稿，设计对应的画面内容：

口播稿：{voiceover_text}

要求：
1. 描述每段口播对应的画面（屏幕录屏/PPT/人物出镜/动画）
2. 标注画面切换时机
3. 标注需要强调的字幕内容
4. 说明画面节奏（快切/慢移/静止）
```

### 步骤 4：添加制作标注

在脚本中补充制作人员需要的信息：
- BGM 选择和音量
- 转场效果建议
- 重点标注（⭐ 核心概念、⚠ 易错点、💡 技巧提示）
- 字幕高亮提示

### 步骤 5：组装输出

按时间轴顺序组装所有镜头，输出 Markdown 分镜脚本和 JSON 结构化数据。

校验时间轴：所有镜头时长之和 ≈ 目标总时长（允许 ±10% 偏差）。

## 口播风格模板

### 轻松科普风
- 开头用问题/故事引入
- 多用比喻和类比
- 语气亲切，像朋友聊天
- 适时加入小幽默

### 学术严谨风
- 开头概述今日要点
- 先定义再展开
- 引用权威来源
- 语气专业但不生硬

### 实战教学风
- 开头展示最终效果
- 手把手教学节奏
- "你可能会遇到..." 预告坑点
- 每步操作后解释为什么

## 参考文件

- 口播稿示例：见 [examples.md](examples.md)
- 风格详细定义：见 [styles.md](styles.md)
