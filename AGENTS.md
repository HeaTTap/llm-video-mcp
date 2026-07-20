# AGENTS.md — llm-video-mcp

## 项目定位

开源 MCP 服务器：让任意编码 Agent（Claude Code / Cursor / Kimi Code 等）在给定 token 预算内"看懂"视频——ffmpeg 场景感知抽帧 + faster-whisper（VAD 门控）转写 + 镜头时间线，由 `token_budget` 反推所有提取参数。

## 技术栈

- Python ≥ 3.10，setuptools，src 布局 `src/llm_video_mcp/`
- 依赖：`mcp>=1.9`、`yt-dlp>=2024.8.6`、`faster-whisper>=1.1.0`（懒加载）、`pillow>=10`、`numpy>=1.26`；**ffmpeg 必须在 PATH 上**
- 测试：pytest（测试视频由 ffmpeg 现场合成）；lint：ruff（line-length 110，E/F/I/UP/B）

## 常用命令

```bash
pip install -e .[dev]
pytest tests -q
ruff check src tests
```

性能验收脚本：`python demo/perf_acceptance.py <video> <whisper_model>`。

## 本仓库 agent 的搜索范围与要求

- 只允许改动本仓库；测试和 demo 必须使用合成视频或 `demo/` 内已有素材，不得把版权不明的外部视频提交进仓库。
- **不得引入需要联网下载模型的启动路径**：whisper 保持懒加载（`transcriber.py:82`），字幕优先路径（sidecar/embedded）不得退化为依赖 whisper；首次转写需从 HuggingFace 下载模型这一点，新增功能不得把它变成基础功能（抽帧/时间线）的前置条件。
- 测试不得依赖外网：不许在测试中下载真实视频或真实模型（CI 无网络依赖设计）。
- 视频平台可用性（yt-dlp 对抖音/西瓜/B站等）随上游变化快，相关结论必须标注实测日期。

## 升级建议有效性 / 采纳规则（本仓定制）

1. 凡改动缓存键、缓存命中逻辑（`pipeline.py`、`cache.py`）的建议：必须附"改前命中/改后不命中"的对比证据，并补参数化测试用例，否则无效。
2. 凡新增模型/依赖的建议：不得要求启动即联网下载；模型必须懒加载，且需在 README 写明首次下载行为。
3. 性能相关声明（如"5 分钟视频 < 180s"）：必须附 `demo/perf_acceptance.py` 的实测输出与日期，不接受估算。
4. token 预算反推逻辑（`budget.py`）变更：必须同步 `tests/test_budget.py`，并说明对既有 budget 取值的兼容性。
5. MCP 工具接口（`server.py` 三个工具）变更：保持向后兼容，Breaking change 需用户批准并同步 `docs/index.md` / glama.json。

## 升级建议 backlog

### 1. result.json 缓存命中判断只含 token_budget，不含 whisper_model 等参数

- **描述**：`src/llm_video_mcp/pipeline.py:70-74` 的缓存命中只比较 `cached["plan"]["token_budget"] == bp.token_budget`；缓存目录键也只是视频内容哈希（`cache.py:20-40`）。同一视频先用 whisper `tiny`、再用 `base`（相同 budget）分析时，第二次直接命中旧缓存返回 tiny 的转写；`lang`、帧定价 `model`、`do_transcribe` 同样不参与命中判断。注：MCP 层 `analyze_video` 未暴露 `whisper_model`，缺陷在直接调用 pipeline / `perf_acceptance.py` 场景触发。建议：命中判断纳入 whisper_model 等影响产出的参数。
- **发现日期**：2026-07-20
- **来源任务**：agent 代码走查（AGENTS.md 建立任务核对）
- **预估价值/成本**：价值中（正确性缺陷，会静默返回错误模型的转写）；成本小（命中条件加字段 + 测试）。
- **状态**：已修复（2026-07-20）：`pipeline.py` 命中判断改为比较完整 `cache_key`（plan 全字段 + do_transcribe + whisper_model + lang；do_transcribe=False 时后两者归一化）。旧 result.json 无 `cache_key` 字段，按未命中自动重算（不兼容旧缓存，无迁移逻辑）。对比证据：修复前同视频 tiny→base 第二次 `cache_hit=True` 且返回 tiny 转写；修复后 `cache_hit=False` 各自独立缓存。参数化测试见 `tests/test_pipeline.py::test_cache_key_covers_output_params`。

### 2. demo GIF 未做

- **描述**：`demo/` 下只有 `qq-demo.mp4`、`synthetic.mp4`、`perf_acceptance.py`、`flite_text.txt`，无任何 GIF 演示；README 也无动图/视频嵌入，只有文字版输出摘录（README:27-44）。立项 checklist 中的 demo GIF 项未完成。
- **发现日期**：2026-07-20
- **来源任务**：agent 发布就绪检查（AGENTS.md 建立任务核对）
- **预估价值/成本**：价值中（开源分发素材，显著影响第一印象）；成本中（录制 + 压缩到可入库大小）。
- **状态**：待评审（排期做）

### 3. README 未附 demo 视频（性能数据已有，可视化证据缺失）

- **描述**：性能验收文字说明已有（README:46，2026-07-20 实测：5 分钟视频 budget=8000，端到端 41s@tiny / 63s@base，CPU only），`demo/perf_acceptance.py` 为对应验收脚本；但 README 未附任何 demo 视频/GIF 链接，读者无法直观看到分析效果。与 backlog #2 可合并实施。
- **发现日期**：2026-07-20
- **来源任务**：agent 发布就绪检查（AGENTS.md 建立任务核对）
- **预估价值/成本**：价值中（README 是 glama/文档站入口）；成本小-中（随 #2 一起产出）。
- **状态**：待评审（排期做）
