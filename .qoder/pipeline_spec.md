# 视频知识提取与制作系统 - 中间产物格式规范

本文档定义流水线各环节之间传递的中间产物（Artifact）的精确格式。

---

## Artifact 0：视频 URL 清单

**文件**：`input/video_urls.txt`

```
# 每行一个 URL，# 开头的为注释
https://www.bilibili.com/video/BV1xx411c7mD
https://www.youtube.com/watch?v=dQw4w9WgXcQ
# 这是备选视频，暂不处理
# https://www.bilibili.com/video/BV1xx411c7mE
```

---

## Artifact 1：单视频知识点

**文件**：`output/extracted/{video_id}_knowledge.json`

**生成者**：video-knowledge-extractor

**消费者**：knowledge-synthesizer

```json
{
  "$schema": "pipeline_spec.md#artifact-1",
  "source": {
    "url": "string, 视频原始URL",
    "platform": "bilibili | youtube",
    "video_id": "string, 平台视频ID (BV号或YouTube ID)",
    "title": "string, 视频标题",
    "author": "string, UP主或频道名称",
    "duration_seconds": "number, 视频总时长(秒)",
    "description": "string, 视频简介",
    "publish_date": "string, ISO日期 YYYY-MM-DD",
    "tags": ["string数组, 视频标签"]
  },
  "knowledge_points": [
    {
      "id": "string, 唯一标识 kp_{source}_{序号}, 如 kp_bv001_001",
      "timestamp_start": "string, HH:MM:SS 格式",
      "timestamp_end": "string, HH:MM:SS 格式",
      "start_seconds": "number, 起始秒数",
      "end_seconds": "number, 结束秒数",
      "title": "string, 知识点标题",
      "content": "string, 知识点完整内容(转写或字幕原文)",
      "keywords": ["string数组, 3-5个关键词"],
      "source_type": "subtitle | asr | ocr | manual",
      "confidence": "number, 0.0-1.0 置信度",
      "screenshot_path": "string|null, 关键帧截图路径"
    }
  ],
  "raw_transcript": "string, 完整字幕/转写全文",
  "extraction_metadata": {
    "extracted_at": "string, ISO 8601 时间戳",
    "method": "subtitle | asr | hybrid",
    "language": "string, 语言代码如 zh-CN",
    "model": "string|null, 使用的ASR模型名称",
    "word_count": "number, 转写字数"
  }
}
```

---

## Artifact 2：融合知识框架（Markdown）

**文件**：`output/synthesized/knowledge_framework.md`

**生成者**：knowledge-synthesizer

**消费者**：script-generator（主要）、用户（人工审核）

```markdown
# [主题名称] - 知识框架

> 综合自 X 位创作者：博主A（来源1）、博主B（来源2）、...
> 原始知识点：Y 个 → 融合后：Z 个独立知识点
> 生成时间：YYYY-MM-DD HH:MM
> 预计视频时长：约 MM 分钟
> 框架版本：1.0

---

## 章节一：章节标题 `[difficulty: basic]` `[est: 5min]`

### 1.1 子主题标题 `[difficulty: basic]`

**核心概念**：一句话概括核心理念

**详细内容**：
融合后的完整讲解文本，包含：
- 概念定义
- 原理解释
- 实际示例
- 注意事项

**各博主讲解差异**：

| 知识点 | 博主A | 博主B | 推荐采用 | 理由 |
|--------|-------|-------|---------|------|
| 要点描述 | A的讲法 | B的讲法 | 结合方案 | 原因 |

**关键术语**：
- **术语1**：定义
- **术语2**：定义

**案例/示例**：[具体代码或操作示例]

**易错点**：
- ⚠ 常见错误1及避免方法
- ⚠ 常见错误2及避免方法

**来源引用**：
- [博主A - 视频标题](URL) @ 00:01:23
- [博主B - 视频标题](URL) @ 00:05:45

---

### 1.2 下一个子主题...

## 章节二：下一个章节...
```

---

## Artifact 3：融合知识卡片（JSON）

**文件**：`output/synthesized/knowledge_cards.json`

**生成者**：knowledge-synthesizer

**消费者**：script-generator

```json
{
  "$schema": "pipeline_spec.md#artifact-3",
  "topic": "string, 主题名称",
  "sources": [
    {
      "video_id": "string",
      "author": "string, 博主名",
      "title": "string, 视频标题",
      "url": "string, 视频URL",
      "knowledge_point_count": "number, 提取的知识点数"
    }
  ],
  "statistics": {
    "total_extracted": "number",
    "unique_after_merge": "number",
    "merged_count": "number",
    "chapters_count": "number",
    "estimated_total_duration_minutes": "number"
  },
  "framework_version": "string, 版本号",
  "generated_at": "string, ISO时间戳",
  "chapters": [
    {
      "id": "string, ch_01",
      "title": "string, 章节标题",
      "order": "number, 排序序号",
      "difficulty": "basic | intermediate | advanced",
      "estimated_duration_minutes": "number",
      "knowledge_cards": [
        {
          "id": "string, kc_001",
          "title": "string, 知识点标题",
          "content": "string, 融合后的完整讲解内容",
          "source_ids": ["string数组, 源知识点ID列表"],
          "best_source": "string, 最佳来源ID",
          "best_reason": "string, 推荐理由",
          "complementary_notes": "string, 补充说明",
          "difficulty": "basic | intermediate | advanced",
          "prerequisites": ["string数组, 前置知识卡片ID"],
          "keywords": ["string数组"],
          "examples": "string|null, 示例代码或操作步骤",
          "common_mistakes": ["string数组, 常见错误"]
        }
      ]
    }
  ]
}
```

---

## Artifact 4：分镜脚本（Markdown）

**文件**：`output/scripts/shot_script.md`

**生成者**：script-generator

**消费者**：用户（录制参考）、video-editor

格式已在 script-generator SKILL.md 中完整定义。

---

## Artifact 5：分镜脚本（JSON）

**文件**：`output/scripts/shot_script.json`

**生成者**：script-generator

**消费者**：video-editor（主要）

```json
{
  "$schema": "pipeline_spec.md#artifact-5",
  "video_title": "string, 最终视频标题",
  "total_duration_seconds": "number, 预估总时长",
  "style": "轻松科普 | 学术严谨 | 实战教学",
  "audience": "初学者 | 进阶学习者 | 从业者",
  "generated_at": "string, ISO时间戳",
  "shots": [
    {
      "id": "string, shot_001",
      "type": "opening | chapter_intro | content | demo | summary | closing | transition",
      "chapter": "string, 所属章节名",
      "title": "string, 镜头标题",
      "start_seconds": "number, 在视频中的起始秒数",
      "duration_seconds": "number, 镜头时长",
      "voiceover": "string, 完整口播文本\n支持换行",
      "tone": "string, 语气描述 如：热情、沉稳、幽默",
      "pace": "slow | medium | medium-fast | fast",
      "screen_description": "string, 画面内容描述",
      "emphasis": "string, 重点标注 ⭐/⚠/💡",
      "bgm": {
        "file": "string|null, BGM文件名",
        "volume": "number, 0.0-1.0",
        "description": "string, BGM风格描述"
      },
      "transition_in": "string, 入场转场 hard_cut|fade_in|slide_left|zoom_in",
      "transition_out": "string, 出场转场",
      "subtitles": [
        {
          "text": "string, 字幕文本",
          "start": "number, 相对镜头的起始秒数",
          "end": "number, 相对镜头的结束秒数",
          "highlight": "boolean, 是否高亮",
          "position": "bottom | center | top"
        }
      ],
      "screen_actions": [
        {
          "action": "string, 画面动作描述",
          "at_second": "number, 动作触发秒数"
        }
      ]
    }
  ]
}
```

---

## Artifact 6：音频对齐数据

**文件**：`output/alignment/map.json`

**生成者**：aeneas / whisperx（video-editor 步骤2）

```json
{
  "fragments": [
    {
      "id": "string, 对应 shot 的 id",
      "begin": "string, HH:MM:SS.mmm",
      "end": "string, HH:MM:SS.mmm",
      "begin_seconds": "number",
      "end_seconds": "number",
      "lines": ["string数组, 对应的文本行"],
      "confidence": "number, 0.0-1.0"
    }
  ]
}
```

---

## Artifact 7：风格分析报告

**文件**：`output/video/style_analysis.json`

**生成者**：style-matcher

**消费者**：style-matcher（自身消费，用于风格应用）

```json
{
  "$schema": "pipeline_spec.md#artifact-7",
  "reference_video": "string, 参考视频路径或URL",
  "analysis_timestamp": "string, ISO时间戳",
  "rhythm": {
    "average_shot_duration_seconds": "number",
    "shot_duration_distribution": {
      "0-2s": "number, 0.0-1.0 占比",
      "2-5s": "number",
      "5-10s": "number",
      "10s+": "number"
    },
    "pace_description": "string"
  },
  "transitions": {
    "types": {
      "hard_cut": "number, 0.0-1.0",
      "fade": "number",
      "slide": "number",
      "zoom": "number"
    },
    "average_transition_duration_seconds": "number"
  },
  "visual_style": {
    "color_palette": ["string数组, hex颜色"],
    "font_family": "string",
    "font_sizes": {
      "title": "number",
      "subtitle": "number",
      "body": "number"
    },
    "text_animation": "string, 文字动画描述",
    "overlay_opacity": "number, 蒙版透明度"
  },
  "audio_style": {
    "bgm_genre": "string",
    "bgm_volume_ratio": "number, 0.0-1.0",
    "voice_eq": "string, 人声EQ描述",
    "sound_effects": ["string数组"]
  },
  "effects": {
    "zoom_in_on_emphasis": "boolean",
    "ken_burns_effect": "boolean",
    "vignette": "boolean"
  }
}
```

---

## Artifact 8：流水线状态

**文件**：`pipeline_state.json`

**生成者/消费者**：video-production-agent

```json
{
  "pipeline_id": "string, UUID",
  "project_name": "string, 项目名称",
  "created_at": "string, ISO时间戳",
  "updated_at": "string, ISO时间戳",
  "config": {
    "target_duration_minutes": "number, 默认15",
    "style": "string, 轻松科普|学术严谨|实战教学",
    "audience": "string, 初学者|进阶学习者|从业者",
    "reference_style_video": "string|null"
  },
  "steps": {
    "extract": {
      "status": "pending | in_progress | completed | failed | skipped",
      "started_at": "string|null",
      "completed_at": "string|null",
      "error": "string|null",
      "retry_count": "number",
      "output_files": ["string数组"]
    },
    "synthesize": { "同上结构" },
    "script": { "同上结构" },
    "edit": { "同上结构" },
    "style": { "同上结构" }
  },
  "current_step": "string, 当前活跃步骤名",
  "errors": [
    {
      "step": "string",
      "timestamp": "string",
      "message": "string",
      "resolved": "boolean"
    }
  ]
}
```

---

## 文件命名规范

| 产物类型 | 命名模式 | 示例 |
|---------|---------|------|
| 单视频知识 | `{video_id}_knowledge.json` | `BV1xx411c7mD_knowledge.json` |
| 知识框架 | `knowledge_framework.md` | (固定名称) |
| 知识卡片 | `knowledge_cards.json` | (固定名称) |
| 分镜脚本MD | `shot_script.md` | (固定名称) |
| 分镜脚本JSON | `shot_script.json` | (固定名称) |
| 初剪视频 | `draft_v1.mp4` | 版本号递增 |
| 最终视频 | `final_v1.mp4` | 版本号递增 |
| 字幕文件 | `{video_name}.srt` | `final_v1.srt` |

## 版本管理

- 视频文件使用 `_v1`, `_v2` 后缀管理版本
- 中间 JSON/MD 产物覆盖更新（旧版不保留）
- 每次完整流水线运行生成新的 `pipeline_id`
