---
name: video-knowledge-extractor
description: Extract knowledge points from video URLs (B站/YouTube). Uses browser-use MCP to get video metadata and subtitles, ASR API for audio transcription, OCR for screen captures. Output structured JSON with timestamps, knowledge points, and source citations. Use when the user provides video URLs and wants to extract knowledge content from them.
---

# Video Knowledge Extractor

从视频 URL 中提取结构化知识点。

## 输入

- 视频 URL 列表（B站 / YouTube）
- 可选：视频平台（bilibili / youtube），默认自动识别

## 输出

`<workspace>/output/extracted/<video_id>_knowledge.json`

```json
{
  "source": {
    "url": "视频URL",
    "platform": "bilibili | youtube",
    "title": "视频标题",
    "author": "UP主/频道名",
    "duration_seconds": 1200,
    "description": "视频简介原文"
  },
  "knowledge_points": [
    {
      "id": "kp_001",
      "timestamp_start": "00:01:23",
      "timestamp_end": "00:02:45",
      "title": "知识点标题",
      "content": "知识点原文/转写文本",
      "keywords": ["关键词1", "关键词2"],
      "source_type": "subtitle | asr | ocr",
      "confidence": 0.95,
      "screenshot_path": "output/extracted/frames/vid_kp_001.png"
    }
  ],
  "raw_transcript": "完整字幕/转写文本",
  "extraction_metadata": {
    "extracted_at": "ISO时间戳",
    "method": "subtitle | asr | hybrid",
    "language": "zh-CN"
  }
}
```

## 工作流

### 步骤 1：获取视频元数据

使用 browser-use MCP 导航到视频页面，获取标题、简介、时长、UP主/频道名。

- B站：等待 `.video-title` 或页面 title 加载
- YouTube：等待 `h1.ytd-watch-metadata` 加载

提取后截图保存页面关键区域供参考。

### 步骤 2：获取字幕/转写文本

**优先使用平台自带字幕**：

- B站：通过 `evaluate_script` 调用 API 获取字幕 JSON（`https://api.bilibili.com/x/web-interface/view?aid=xxx` 获取 cid，再请求字幕接口）
- YouTube：使用 `evaluate_script` 获取 `ytInitialPlayerResponse.captions`，下载字幕 XML

**无字幕时使用 ASR**：

1. 使用 `yt-dlp` 下载视频音频（仅音频轨道）：
   ```bash
   yt-dlp -f "bestaudio" -o "output/temp/%(id)s.%(ext)s" "<URL>"
   ```
2. 调用 Whisper 进行转写：
   ```bash
   whisper "output/temp/<video_id>.m4a" --model medium --language zh --output_dir output/transcripts/ --output_format json
   ```
3. 解析 Whisper 输出的 JSON，获取带时间戳的转写文本

**备选方案**：调用阿里云 ASR API（需配置 `ALIYUN_ACCESS_KEY` 环境变量）

### 步骤 3：提取知识点

将转写文本按自然段落分块，调用 LLM 进行知识点识别：

**Prompt 模板**：
```
你是一位知识提取专家。请从以下视频转写文本中提取所有独立的知识点。

要求：
1. 每个知识点必须独立、完整、可理解
2. 标注知识点的起始和结束时间戳
3. 提取 3-5 个关键词
4. 保留原文引用（原文片段）
5. 去重：相似内容合并为一个知识点

转写文本：
{transcript_text}

请以 JSON 数组格式输出，每项包含 title, timestamp_start, timestamp_end, content, keywords。
```

### 步骤 4：屏幕截图 OCR（仅屏幕录屏类视频）

如果视频为屏幕录屏/教程类（标题含"教程/实操/演示"等关键词）：

1. 每隔 30 秒截取一帧：
   ```bash
   ffmpeg -i "video.mp4" -vf "fps=1/30" "output/extracted/frames/%04d.png"
   ```
2. 使用 Tesseract OCR 识别每帧中的文字（中文）：
   ```bash
   tesseract frame.png stdout -l chi_sim
   ```
3. 将 OCR 结果按帧序号关联到知识点 JSON 中

### 步骤 5：汇总输出

将所有来源的知识点合并，按时间戳排序，输出最终 JSON。

## 配置

在项目根目录创建 `.env` 文件：

```
# 必选
ANTHROPIC_API_KEY=sk-ant-xxx        # LLM API（知识提取）
# 或
OPENAI_API_KEY=sk-xxx

# 可选 - ASR 备选
ALIYUN_ACCESS_KEY_ID=xxx
ALIYUN_ACCESS_KEY_SECRET=xxx

# 可选 - OCR
BAIDU_OCR_API_KEY=xxx
BAIDU_OCR_SECRET_KEY=xxx
```

## 注意事项

- 优先使用平台字幕，ASR 为备选方案
- B站部分视频无 CC 字幕，需验证 `subtitle` 字段是否存在
- 长视频（>1小时）建议分批次提取知识点，避免单次 LLM 调用 token 超限
- 生成的知识点 JSON 文件较大时，同时输出一份 Markdown 摘要便于快速预览
