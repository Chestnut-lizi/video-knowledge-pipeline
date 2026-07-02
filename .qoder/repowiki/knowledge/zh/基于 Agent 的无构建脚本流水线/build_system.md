该项目目前**不存在传统的工程化构建系统**（如 Makefile、Dockerfile、CI/CD 配置文件或包管理构建脚本）。

其“构建”与“运行”逻辑完全依赖于 **Qoder AI Agent** 的编排能力，具体表现为：

1.  **编排式执行**：通过 `.qoder/agents/video-production-agent.md` 定义了一个五步流水线（提取 -> 融合 -> 脚本 -> 剪辑 -> 风格化）。Agent 负责读取状态文件 `pipeline_state.json`，按顺序调用各个 Skill 并校验中间产物。
2.  **产物驱动**：流水线的推进依赖于文件系统上的中间产物（Artifacts），其格式在 `.qoder/pipeline_spec.md` 中严格定义（如 `knowledge_cards.json`, `shot_script.md` 等）。
3.  **环境配置**：依赖本地环境变量（`.env`）配置 LLM API 密钥及外部服务（ASR/OCR），无容器化部署方案。
4.  **开发约定**：开发者需遵循 Agent 定义的目录结构（`input/` 存放素材，`output/` 存放产物），并通过自然语言指令触发 Agent 执行特定步骤，而非运行编译命令。