---
name: style-matcher
description: Analyze reference video editing styles (cutting rhythm, shot duration distribution, transition types, fonts, colors, effects) and apply them to draft videos. Use when matching a target video's editing style, applying style templates, or creating consistent video series with unified aesthetics.
---

# Style Matcher

分析参考视频的剪辑风格，并将其应用到初剪视频上，生成风格统一的最终成品。

## 输入

- 参考风格视频：`input/reference/style_video.mp4`（或 URL）
- 初剪视频：`output/video/draft_v1.mp4`
- 分镜脚本：`output/scripts/shot_script.json`
- 可选：风格描述文本（"快节奏、多跳切、文字动画丰富"）

## 输出

`<workspace>/output/video/final_v1.mp4` — 风格化后的最终视频

`<workspace>/output/video/style_analysis.json` — 风格分析报告

```json
{
  "reference_video": "input/reference/style_video.mp4",
  "analysis_timestamp": "ISO时间戳",
  "rhythm": {
    "average_shot_duration_seconds": 4.2,
    "shot_duration_distribution": {
      "0-2s": 0.15, "2-5s": 0.45, "5-10s": 0.30, "10s+": 0.10
    },
    "pace_description": "快节奏，短镜头为主，适合信息密度高的知识类视频"
  },
  "transitions": {
    "types": {
      "hard_cut": 0.60,
      "fade": 0.10,
      "slide": 0.15,
      "zoom": 0.10,
      "other": 0.05
    },
    "average_transition_duration_seconds": 0.3
  },
  "visual_style": {
    "color_palette": ["#1a1a2e", "#e94560", "#0f3460"],
    "font_family": "思源黑体",
    "font_sizes": {"title": 48, "subtitle": 28, "body": 20},
    "text_animation": "逐字出现 + 轻微弹跳",
    "overlay_opacity": 0.15
  },
  "audio_style": {
    "bgm_genre": "电子/科技感",
    "bgm_volume_ratio": 0.25,
    "sound_effects": ["whoosh_transition", "click_emphasis", "ding_highlight"],
    "voice_eq": "略微提升中高频，增加清晰度"
  },
  "effects": {
    "zoom_in_on_emphasis": true,
    "ken_burns_effect": true,
    "glitch_transition": false,
    "text_highlight_color": "#e94560"
  }
}
```

## 工作流

### 步骤 1：分析参考视频

**方案 A：本地视频分析**

使用 FFprobe 提取基础信息：
```bash
ffprobe -v quiet -print_format json -show_format -show_streams input/reference/style_video.mp4
```

提取关键帧进行视觉分析：
```bash
# 每秒提取一帧用于风格分析
ffmpeg -i input/reference/style_video.mp4 -vf "fps=1" output/temp/style_frames/%04d.png
```

使用场景检测分析镜头切换：
```bash
ffmpeg -i input/reference/style_video.mp4 \
  -vf "select='gt(scene,0.3)',showinfo" \
  -vsync vfr output/temp/scene_changes/%04d.png
```

**方案 B：通过 browser-use MCP 分析在线视频**

如果参考视频为在线 URL：
1. 使用 browser-use MCP 导航到视频页面
2. 截取多个时间点的画面做视觉参考
3. 分析视频播放器的弹幕/评论密度（了解观众反馈最热烈的片段）

### 步骤 2：LLM 多模态风格分析

将提取的关键帧发送给多模态 LLM 进行分析：

```
请分析以下视频帧的视觉风格：

参考帧已提供（共 10 张关键画面截图）。

请分析并输出 JSON：
1. 整体色调/配色方案
2. 字体风格（中文字体、大小、粗细）
3. 文字动画/出现方式
4. 画面构图特点
5. 特效类型（缩放、滑动、光效等）
6. 画面信息密度
7. 是否为人物出镜 + 屏幕录屏的混合模式

同时根据帧间变化推测：
8. 镜头切换节奏（通过帧差异判断）
9. 转场类型
10. 整体情绪氛围
```

### 步骤 3：生成风格参数

将 LLM 分析结果量化为可执行的风格参数：

```python
style_params = {
    "shot_duration": {
        "min": 1.5,      # 最短镜头（秒）
        "max": 8.0,      # 最长镜头（秒）
        "target": 4.0,   # 目标平均镜头时长（秒）
    },
    "transitions": {
        "default": "hard_cut",
        "chapter_change": "fade_to_black",
        "emphasis": "zoom_in",
        "duration": 0.3,
    },
    "subtitles": {
        "font": "Source Han Sans CN",
        "size": 32,
        "color": "#FFFFFF",
        "highlight_color": "#e94560",
        "position": "bottom_center",
        "animation": "typewriter",
    },
    "overlays": {
        "color_overlay": "#1a1a2e",
        "opacity": 0.1,
        "vignette": True,
    },
    "audio": {
        "bgm_volume": 0.25,
        "voice_boost_db": 2,
        "eq_profile": "clarity",
    }
}
```

### 步骤 4：应用风格到初剪视频

#### 4.1 调整剪辑节奏

分析初剪视频的每个镜头时长，与目标风格对比：

```python
for shot in draft_shots:
    current_duration = shot["duration_seconds"]
    target_duration = style_params["shot_duration"]["target"]
    
    if current_duration > style_params["shot_duration"]["max"]:
        # 镜头过长 → 加速或切分
        if shot["type"] == "content":
            # 内容镜头：加速播放（1.1x - 1.3x）
            apply_speed_change(shot, ratio=target_duration/current_duration)
        else:
            # 非内容镜头：裁剪到目标时长
            trim_shot(shot, target_duration)
```

#### 4.2 替换转场效果

根据风格参数替换转场：

```bash
# 示例：在镜头间添加 zoom 转场
ffmpeg -i shot1.mp4 -i shot2.mp4 \
  -filter_complex "[0:v]scale=iw*1.2:ih*1.2,zoompan=z='min(zoom+0.0015,1.5)':d=15:s=1920x1080[v0]; \
                   [v0][1:v]xfade=transition=zoom:duration=0.5:offset=3.0" \
  output_with_transition.mp4
```

#### 4.3 应用字幕样式

使用 FFmpeg 的 `subtitles` 或 `drawtext` 滤镜应用样式化字幕：

```bash
ffmpeg -i draft_v1.mp4 \
  -vf "subtitles=draft_v1.srt:force_style='FontName=Source Han Sans CN,FontSize=32,PrimaryColour=&HFFFFFF&,OutlineColour=&H000000&,Outline=2'" \
  -c:a copy output_with_styled_subs.mp4
```

#### 4.4 添加视觉效果

- 色彩分级：应用 LUT 或色彩调整
- 蒙版叠加：添加参考视频的暗角/遮罩风格
- 缩放特效：在重点内容处添加 Ken Burns 效果

### 步骤 5：音频后期

```bash
# 人声增强（提高清晰度）
ffmpeg -i draft_v1.mp4 \
  -af "highpass=f=80,lowpass=f=12000,equalizer=f=3000:t=q:w=1:g=2,equalizer=f=8000:t=q:w=2:g=1" \
  -c:v copy output_voice_enhanced.mp4

# 添加风格化 BGM + 音效
ffmpeg -i output_voice_enhanced.mp4 \
  -i input/bgm/styled_bgm.mp3 \
  -filter_complex "[1:a]volume=0.25[bgm];[0:a][bgm]amix=inputs=2:duration=first[aout]" \
  -map 0:v -map "[aout]" \
  -c:v copy -c:a aac \
  output/video/final_v1.mp4
```

### 步骤 6：质量校验

对比最终视频与参考视频：
1. 镜头切换节奏相似度（平均时长偏差 < 15%）
2. 色调一致性（主色调色差 < 5%）
3. 字幕风格匹配度
4. 整体观感评分（人工确认）

产出风格对比报告 `output/video/style_comparison.md`。

## 风格预设模板

支持以下预设风格（无需参考视频）：

| 模板名 | 特点 | 适用场景 |
|--------|------|---------|
| `tech-review` | 快节奏、深色背景、霓虹色强调、文字动画丰富 | 科技评测 |
| `tutorial-calm` | 慢节奏、浅色背景、柔色系、逐步展开 | 教程教学 |
| `storytelling` | 中速、暖色调、淡入淡出、留白多 | 知识科普 |
| `minimalist` | 硬切为主、黑白灰、无特效、依赖内容 | 深度分析 |

## 参考文件

- 风格参数完整说明：见 [style_params.md](style_params.md)
- FFmpeg 特效命令集：见 [effects.md](effects.md)
