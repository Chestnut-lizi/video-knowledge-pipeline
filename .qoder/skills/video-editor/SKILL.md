---
name: video-editor
description: Automatically edit knowledge videos by aligning voiceover recordings with scripts, splicing screen capture segments, and adding transitions, subtitles (SRT), and background music using FFmpeg and moviepy. Use when processing recorded voiceover audio and screen capture footage according to a shot script.
---

# Video Editor

将口播录音和屏幕录屏按分镜脚本自动剪辑为完整视频。

## 前置条件

- 分镜脚本 JSON：`output/scripts/shot_script.json`
- 口播录音文件：`input/voiceover.mp3`（或 .wav/.m4a）
- 屏幕录屏素材：`input/screencast/` 目录下的视频文件
- FFmpeg 已安装并在 PATH 中
- Python 3.9+ 已安装（用于 moviepy 精细控制）

## 输出

`<workspace>/output/video/draft_v1.mp4` — 初剪视频

`<workspace>/output/video/draft_v1.srt` — 字幕文件

`<workspace>/output/video/project.json` — 剪辑工程文件（可重新导入调整）

## 工作流

### 步骤 1：环境检查

验证依赖：
```bash
ffmpeg -version
python -c "import moviepy; print(moviepy.__version__)"
```

安装缺失依赖：
```bash
pip install moviepy pydub aeneas
```

### 步骤 2：口播与脚本对齐

使用强制对齐工具将口播录音与脚本文字对齐，获取每个镜头的精确起止时间。

**方案 A：aeneas（推荐）**

```bash
python -m aeneas.tools.execute_task \
  input/voiceover.mp3 \
  output/scripts/voiceover_full.txt \
  "task_language=zh|is_text_type=plain|os_task_file_format=json" \
  output/alignment/map.json
```

解析 `map.json` 获取每个片段的时间边界。

**方案 B：WhisperX 词级对齐**

```bash
whisperx input/voiceover.mp3 --model medium --language zh --align_model WAV2VEC2_ASR_LARGE_LV60K_960H --output_dir output/alignment/
```

### 步骤 3：口播音频切分

根据对齐结果，将口播音频按镜头切分为独立片段：

```python
from pydub import AudioSegment

audio = AudioSegment.from_file("input/voiceover.mp3")
for shot in shot_script["shots"]:
    start_ms = shot["start_seconds"] * 1000
    end_ms = start_ms + shot["duration_seconds"] * 1000
    segment = audio[start_ms:end_ms]
    segment.export(f"output/temp/audio_{shot['id']}.wav", format="wav")
```

### 步骤 4：录屏素材匹配

根据每个镜头的 `screen_description`，匹配合适的录屏素材段：

1. 如果素材有标注时间对应关系，直接匹配
2. 如果没有标注，使用内容相似度匹配：
   - 对录屏素材做定期截图
   - 用 OCR 提取截图文字
   - 与脚本的 `screen_description` 做语义匹配
   - 选择最匹配的片段

```python
# 使用 moviepy 从录屏中截取对应片段
from moviepy.editor import VideoFileClip

clip = VideoFileClip("input/screencast/session_1.mp4")
subclip = clip.subclip(start_time, end_time)
subclip.write_videofile(f"output/temp/video_{shot['id']}.mp4")
```

### 步骤 5：组装与转场

使用 moviepy 按时间轴拼接所有镜头，添加转场：

```python
from moviepy.editor import VideoFileClip, AudioFileClip, concatenate_videoclips, CompositeVideoClip
from moviepy.video.fx import fadein, fadeout

clips = []
for shot in shot_script["shots"]:
    video = VideoFileClip(f"output/temp/video_{shot['id']}.mp4")
    audio = AudioFileClip(f"output/temp/audio_{shot['id']}.wav")
    video = video.set_audio(audio)
    
    # 应用转场
    if shot.get("transition") == "fade_in":
        video = video.fx(fadein, duration=0.5)
    elif shot.get("transition") == "crossfade":
        video = video.crossfadeout(0.5)
    
    clips.append(video)

final = concatenate_videoclips(clips, method="compose")
final.write_videofile("output/video/draft_v1.mp4", codec="libx264", audio_codec="aac")
```

### 步骤 6：生成字幕

从口播稿生成 SRT 字幕文件：

```python
def generate_srt(shot_script, output_path):
    """根据分镜脚本中的字幕数据生成 SRT 文件"""
    import datetime
    
    with open(output_path, 'w', encoding='utf-8') as f:
        index = 1
        cumulative_time = 0.0  # 累计时间偏移
        
        for shot in shot_script["shots"]:
            for sub in shot.get("subtitles", []):
                start = cumulative_time + sub["start"]
                end = cumulative_time + sub["end"]
                
                start_td = datetime.timedelta(seconds=start)
                end_td = datetime.timedelta(seconds=end)
                
                # SRT 格式: HH:MM:SS,mmm
                start_str = str(start_td).replace('.', ',')[:11]
                end_str = str(end_td).replace('.', ',')[:11]
                
                f.write(f"{index}\n")
                f.write(f"{start_str} --> {end_str}\n")
                f.write(f"{sub['text']}\n\n")
                index += 1
            
            cumulative_time += shot["duration_seconds"]
```

### 步骤 7：添加背景音乐

1. 选择合适的 BGM 文件（根据脚本中的 BGM 描述）
2. 调整音量至指定级别（通常 20-30%）
3. 循环/裁剪 BGM 匹配视频总时长
4. 混合音轨

```bash
# 使用 FFmpeg 混合音轨
ffmpeg -i output/video/draft_v1.mp4 \
  -i input/bgm/background.mp3 \
  -filter_complex "[1:a]volume=0.25,aloop=loop=-1:size=2e+09[bgm];[0:a][bgm]amix=inputs=2:duration=first[aout]" \
  -map 0:v -map "[aout]" \
  -c:v copy -c:a aac \
  output/video/draft_v1_with_bgm.mp4
```

### 步骤 8：输出质检

自动检查：
- 视频时长与脚本预估时长偏差 < ±10%
- 音频无断点、无爆音
- 字幕时间轴与语音对齐
- 画面切换点与口播节奏匹配

产出质检报告 `output/video/qa_report.md`。

## 环境配置

```bash
# macOS
brew install ffmpeg

# Windows (以管理员运行 PowerShell)
winget install ffmpeg

# Python 依赖
pip install moviepy pydub aeneas whisperx
```

## 参考文件

- FFmpeg 常用命令速查：见 [ffmpeg_cheatsheet.md](ffmpeg_cheatsheet.md)
- 转场效果库：见 [transitions.md](transitions.md)
