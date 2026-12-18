# LLM-Wiki 全局目录规范与操作边界（AGENTS.md）

本目录既是 Obsidian 双链知识库（人读），也是个人 Agent 的长程结构化记忆底座（机读），兼容 `nanobot`、`OpenClaw` 与 `Claude Code`。

## 1. 目录职责与代码级读写边界

| 目录 / 文件 | 用途 | 写入权限边界 |
| :--- | :--- | :--- |
| `SOUL.md` / `USER.md` | 助手性格铁律与个人画像 | 会话启动默认加载；人工主导修订 |
| `memory/MEMORY.md` | 跨任务高价值长期事实索引 | 仅保留精炼事实与指向 `memory/wiki/index.md` 的入口 |
| `sources/` | 原始口播样本（`oral-samples/`）与收藏文章（`articles/`） | **只读归档层**：入库后严禁覆盖篡改原文 |
| `craft/voice/` | 个人四维口播声纹画像与 `golden-pairs.md` 原声对照样本 | 由 `oral-ingest` 与 `oral-evolve` 持续演化 |
| `writing/` | 口播脚本与多平台内容产出（含子域 `writing/AGENTS.md`） | 进入写作任务时必须先读 `writing/AGENTS.md` |
| `ideas/` | 选题种子（`topics.md`）与生活点子（`life.md`） | **人工原创保护区**：严禁 AI 自动写入，保护人格纯度 |
| `reflections/principles.md` | 个人处事与生活原则双链库 | 支持午间/睡前定时摘取本人原话进行自我提醒 |
| `todo.md` | 零摩擦一句话待办收集箱 | 随手记入，月度 `Lint` 清理僵尸项 |

## 2. 三大基础动作（Ingest / Query / Lint）

1. **Ingest（写入侧摊销）**：收到外部文章或历史口播稿时，一次性完成评分、找论证盲区、提炼声纹并织入 `[[wikilink]]` 双向链接，避免黑盒切片破坏语感。
2. **Query（渐进式按需深读）**：先读 `memory/wiki/index.md` 与对应子域 `AGENTS.md`，长文遵循 `Inline & Spill` 仅内联摘要，需要细节再按路径展开。
3. **Lint（月度镜像体检）**：每月运行 `pagent lint` 扫描断链、积压 `unread` 素材与注意力偏移盲区。
