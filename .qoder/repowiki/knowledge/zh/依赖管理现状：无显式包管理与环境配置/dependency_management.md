## 1. 系统/方法概述
当前仓库**未包含任何显式的依赖管理配置文件**（如 `requirements.txt`, `package.json`, `go.mod`, `pyproject.toml` 等）。项目被定义为一套基于 **Qoder AI Agent** 的自动化视频制作流水线规范，其“依赖”主要体现为对**外部系统工具**和**环境变量**的隐式要求，而非通过包管理器进行版本锁定和分发。

## 2. 关键文件与位置
- **`.env.example`**: 唯一存在的配置模板文件，用于声明运行时所需的环境变量（API Keys）。
- **`.qoder/pipeline_spec.md`**: 定义了流水线的输入输出产物格式，间接指出了各环节所需的处理能力（如 ASR、OCR）。
- **`.qoder/skills/*/SKILL.md`**: 在各个 Skill 的定义中，通过 Bash 命令片段隐式声明了所需的第三方工具和库：
    - `video-knowledge-extractor`: 依赖 `yt-dlp`, `whisper`, `ffmpeg`, `tesseract`。
    - `video-editor`: 依赖 `ffmpeg`, `python3`, `moviepy`, `pydub`, `aeneas`。
    - `style-matcher`: 依赖 `ffprobe`, `ffmpeg`。

## 3. 架构与约定
- **工具链驱动**: 项目架构高度依赖宿主机的全局环境。它假设执行环境中已经安装了 Python 3.9+、FFmpeg 以及相关的 CLI 工具。
- **环境变量配置**: 采用 `.env` 文件管理敏感信息（如 `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `ALIYUN_ACCESS_KEY_ID`），这是目前唯一明确的配置管理实践。
- **脚本化安装建议**: 在 `video-editor/SKILL.md` 中提供了简单的 `pip install` 命令示例，但这仅作为文档提示，缺乏可执行的自动化安装脚本或环境隔离机制（如 `venv` 或 `conda`）。

## 4. 开发者应遵循的规则
- **手动环境准备**: 开发者必须在运行流水线前，手动确保系统中已安装所有提到的二进制工具（FFmpeg, Tesseract 等）。
- **依赖版本不确定性**: 由于缺少锁文件（Lockfile），不同环境下安装的 Python 库（如 `moviepy`）版本可能不一致，可能导致行为差异或兼容性问题。
- **配置安全**: 严禁将 `.env` 文件提交至版本控制系统，应基于 `.env.example` 创建本地配置。
- **建议改进**: 为提高项目的可复现性，建议补充 `requirements.txt` 或 `pyproject.toml` 来明确 Python 依赖及其版本范围，并提供 `Dockerfile` 以固化系统级工具的版本。