---
name: wiki-ops
description: 基于 Karpathy LLM-Wiki 范式执行日常素材四步深加工入库（Ingest）、渐进式按需检索（Query）与月度盲区体检（Lint）。
---

# 个人知识库操作技能（LLM-Wiki Ops）

遵循 `AGENTS.md` 中的目录权限边界，在纯文本双链 Markdown 库上执行三大核心动作：

## 1. 严守两条代码级红线
- **`ideas/` 人工保护区**：严禁 AI 自动向 `ideas/` 写入任何模型发散的点子；仅在用户明确以 `/idea` 录入原话时原样追加，或在进入 `writing/` 起草时只读引用。
- **`sources/` 只读归档区**：外部文章或原始口播稿一旦入库，绝不覆盖修改原文。

## 2. 四步深加工入库（Ingest）
收到用户转发的文章、播客或读书片段时（可调用 `pagent ingest-article`）：
1. **1~5 星相关度打分**：对照 `USER.md` 与近期关注主线评分；
2. **挑论证盲区**：标出原文未经证实或以偏概全的论点，作为后续思考种子；
3. **事实核查锚点**：列出关键数据与前提；
4. **延伸洞察与双链编织**：写出模型独立推论及是否适合改写为口播选题，建立 `[[wikilink]]` 反向链接并标记 `status: unread`。

## 3. 月度体检与未读重推（Lint & Nudge）
- 每日通过 `pagent nudge unread` 挑 2 篇 `status: unread` 素材带回讨论，聊透后改为 `status: read`。
- 每月通过 `pagent lint` 检查断链、清理超过 90 天未动的僵尸待办，并输出各领域投入分布，帮助用户发现视野盲区。
