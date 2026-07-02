---
name: knowledge-synthesizer
description: Merge and synthesize knowledge points from multiple video sources. Uses LLM to deduplicate, categorize, compare creator strengths, and generate a unified hierarchical knowledge framework. Output a complete Markdown outline with detailed knowledge cards. Use when consolidating extracted knowledge from multiple videos into one coherent structure.
---

# Knowledge Synthesizer

将多个视频的知识点进行去重、分类、对比、融合，生成统一的知识框架。

## 输入

`<workspace>/output/extracted/` 目录下的多个 `*_knowledge.json` 文件

每个文件包含单个视频的结构化知识点（由 video-knowledge-extractor 产出）。

## 输出

### 主要输出：知识框架

`<workspace>/output/synthesized/knowledge_framework.md`

```markdown
# [主题名称] - 知识框架

> 综合自 X 位创作者，共 Y 个知识来源
> 生成时间：YYYY-MM-DD HH:MM

## 章节一：主题A

### 1.1 子主题A-1

**核心概念**：[一句话概括]

**详细内容**：
[融合后的完整讲解，综合多位博主的优点]

**各博主讲解差异**：
| 知识点 | 博主A（来源1） | 博主B（来源2） | 博主C（来源3） | 推荐采用 |
|--------|---------------|---------------|---------------|---------|
| 要点1 | A的讲法 | B的讲法 | C的讲法 | B+C 结合 |
| 要点2 | ... | ... | ... | A 的比喻最形象 |

**关键术语**：
- 术语1：定义
- 术语2：定义

**示例/案例**：[融合后的最佳示例]

**易错点**：[综合各博主提到的注意事项]

### 1.2 子主题A-2
...

## 章节二：主题B
...
```

### 辅助输出

`<workspace>/output/synthesized/knowledge_cards.json`

```json
{
  "topic": "主题名称",
  "sources": [
    {"video_id": "xxx", "author": "博主A", "url": "..."}
  ],
  "total_knowledge_points": 45,
  "unique_knowledge_points": 32,
  "merged_count": 13,
  "framework_version": "1.0",
  "chapters": [
    {
      "id": "ch_01",
      "title": "章节标题",
      "order": 1,
      "estimated_duration_minutes": 8,
      "knowledge_cards": [
        {
          "id": "kc_001",
          "title": "知识点标题",
          "content": "融合后的完整内容",
          "source_ids": ["kp_003", "kp_007", "kp_012"],
          "best_source": "kp_007",
          "best_reason": "讲解最清晰，比喻生动",
          "complementary_notes": "补充了来源 kp_003 的案例和 kp_012 的注意事项",
          "difficulty": "basic | intermediate | advanced",
          "prerequisites": ["kc_000"]
        }
      ]
    }
  ]
}
```

## 工作流

### 步骤 1：加载所有知识点

读取 `output/extracted/` 下所有 `*_knowledge.json` 文件，汇总为知识点列表。

检查每个文件的结构完整性（必含 `knowledge_points` 数组和 `source` 对象）。

### 步骤 2：LLM 去重与分类

**第一轮 LLM 调用 — 聚类与去重**：

将所有知识点标题列表发送给 LLM，要求进行语义聚类：

```
你将收到来自多个视频的知识点标题列表。请执行以下操作：

1. **语义聚类**：将相同或高度相关的知识点归为一组
2. **去重判断**：对每组内的知识点判断：
   - "identical"：完全重复，合并
   - "overlapping"：部分重叠，可合并补全
   - "complementary"：互相补充，都保留
3. **输出聚类结果**：每组一个 ID，列出成员知识点及合并建议

知识点列表：
{kp_titles_json}
```

### 步骤 3：逐类融合

**第二轮 LLM 调用 — 逐类融合**（对每个聚类分别调用，控制 token 消耗）：

```
请将以下同一主题的知识点融合为一段完整、流畅、逻辑清晰的讲解。

源知识点：
{cluster_knowledge_points_json}

要求：
1. 取各博主之长：保留最清晰的解释、最生动的比喻、最实用的案例
2. 补其短：如果某处讲解不够深入，用其他博主的要点补充
3. 逻辑连贯：按认知顺序组织（由浅入深、由概念到应用）
4. 标注融合来源：每个段落注明吸纳了哪位博主的哪个要点

输出格式：
{
  "merged_title": "...",
  "merged_content": "...",
  "source_attribution": [...],
  "difficulty": "basic|intermediate|advanced"
}
```

### 步骤 4：构建知识框架树

将融合后的知识点按主题分组，构建层级结构。

生成逻辑：
1. 识别知识点之间的前置依赖关系
2. 按"基础 → 进阶"难度排序
3. 生成 2-3 层的章节结构

### 步骤 5：生成对比分析

对每个知识点，生成"各博主讲解差异"对比表：

```
请对比以下同一知识点在不同博主视频中的讲解差异：

知识点：{knowledge_point_title}

博主A讲解（来源1）：{source_1_content}
博主B讲解（来源2）：{source_2_content}
博主C讲解（来源3）：{source_3_content}

请分析：
1. 每位博主的讲解特点（风格、角度、深度）
2. 各自的优点和不足
3. 推荐最佳组合方案
```

### 步骤 6：输出最终产物

1. 生成 `knowledge_framework.md`（Markdown 知识大纲）
2. 生成 `knowledge_cards.json`（结构化知识卡片）
3. 生成 `synthesis_report.md`（融合报告，含统计数据）

## 参考文件

- 详细 Prompt 模板：见 [prompts.md](prompts.md)
- 融合策略说明：见 [strategies.md](strategies.md)
