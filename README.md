# Personal Super-Agent — 全场景个人 AI 助手（含个人风格口播引擎 & LLM-Wiki）

一套不局限于工作场景、覆盖日常创作、阅读沉淀与生活减负的开源个人助手仓库。架构融合了三项核心设计：

1. **个人风格口播与多平台创作引擎**：上传你过往的口播稿或参考文档 -> 自动提取**四维个人表达声纹**（叙事钩子、句长呼吸感、自然口头连接词、反 AI 套话黑名单）与黄金对照样本 -> 给定任意新主题即可生成属于你本人语感的**口播逐字稿 + 提词器气口版 + 30 秒短视频钩子版**，并支持根据你录制前的定稿修改（Diff）自动进化风格规则。
2. **Karpathy `LLM-Wiki` 纯文本双链知识库**（参考 ByteTech《个人 Agent 的最后一块拼图》）：零向量数据库依赖，纯 Markdown + `[[wikilink]]` 双向链接 + Obsidian 直连。内置「四步深加工入库（`Ingest`）」「渐进式按需检索（`Query`）」「月度盲区镜像体检（`Lint`）」以及代码级强制保护的 **`ideas/` 人工原创保护区**。
3. **DeepSeek `Super-agent` 双层低打扰运行时**：常驻轻量 **Router 层**（维护全局连续记忆、强制即时通讯单次回复 `<=100` 词）+ 异步隔离 **Worker 工单层**（写长稿、深读入库不阻塞日常聊天）+ **Fast-Path 快路径过滤与话题订阅直通**。同时原生兼容 **[HKUDS/nanobot](https://github.com/HKUDS/nanobot)**、**OpenClaw** 与 **Claude Code**，可一键接入微信、飞书、Telegram 与 WebUI。

---

## 快速上手（零重型依赖，Python 3.11+ 开箱即跑）

```bash
# 1. 安装命令行工具 pagent
pip install -e .

# 2. 上传你的历史口播稿或参考文档，提取个人表达声纹（--role self 代表本人原稿，reference 代表外部对标稿）
pagent oral-ingest ./vault/sources/oral-samples/sample-01-starter.md --title "为什么记录工具越复杂越坚持不下去" --role self

# 3. 给出任意主题，生成符合你本人风格的多版本口播稿（逐字稿 + 提词器版 + 30秒钩子版）
pagent oral-draft "为什么普通人搭个人助手别一上来就搞向量数据库" --minutes 2.5

# 4. 录制前若你顺手改顺了几个词，对比初稿与定稿，让声纹规则自动晋升（emerging -> established -> validated）
pagent oral-evolve ./vault/writing/scripts/<初稿>.md ./<你的定稿>.md
```

### 配置大模型 API（支持 DeepSeek / OpenAI / OpenRouter / 本地 Ollama）

未配置 API Key 时，`pagent` 会自动使用本地启发式模板引擎完成声纹统计、反 AI 味审校与结构化草稿生成；配置环境变量后即自动启用大模型深度生成：

```bash
export LLM_API_KEY="sk-your-api-key"
export LLM_BASE_URL="https://api.deepseek.com/v1"   # 或 https://openrouter.ai/api/v1 / 本地 Ollama 地址
export LLM_ROUTER_MODEL="deepseek-chat"
export LLM_WORKER_MODEL="deepseek-chat"
```

---

## 日常全场景高频用法

```bash
# 随手记待办、口播灵感（直入人工保护区 ideas/）或个人清醒原则
pagent capture idea-topic "聊一期：为什么下班后越刷短视频越累"
pagent capture principle "纠结吃什么超过3分钟时，直接在常去的两家店里抛硬币决定"
pagent capture todo "周末整理衣柜换季衣物"

# 刷到好文章一键四步深加工入库（打分 + 挑逻辑盲区 + 事实核查锚点 + 延伸洞察，标为 unread）
pagent ingest-article ./some-article.md --title "某篇深度长文" --url "https://example.com/post"

# 主动唤醒：每日挑 2 篇未读收藏带回陪聊 / 睡前用你自己写下的原则原话提醒自己
pagent nudge unread
pagent nudge principle

# 月度体检：检查 [[wikilink]] 断链、清理积压未读、照见近期注意力偏移盲区
pagent lint
```

---

## 接入微信 / 飞书 / Telegram / Obsidian 多端协同

1. **Obsidian 双链可视化**：打开 Obsidian -> `打开本地仓库（Open folder as vault）` -> 选择本仓库下的 `./vault` 目录，即可直观浏览全部口播稿、原则与文章之间的双向链接图谱。
2. **挂载 `nanobot` 多渠道聊天网关**：本仓库 `./vault` 完全遵循 `HKUDS/nanobot`（及 `OpenClaw`）的工作区与 `SKILL.md` 规范：
   ```bash
   pip install -e ".[gateway]"
   cp config/nanobot.example.json config/nanobot.local.json
   # 填入你的飞书/Telegram/模型配置后启动常驻网关：
   nanobot gateway --config ./config/nanobot.local.json --workspace ./vault
   ```

---

## 目录结构说明

```text
.
├── config/                         # 运行时与多渠道网关配置模板
├── src/personal_agent/
│   ├── oral/                       # 个人风格口播核心引擎（profiler / writer / evolver）
│   ├── wiki/                       # Karpathy LLM-Wiki 引擎与读写权限守卫（guard / ops）
│   ├── runtime/                    # Super-agent 双层路由、Fast-Path 订阅直通与 Watchdog
│   └── cli.py                      # pagent 命令行入口
├── tests/                          # 自动化单元测试套件
└── vault/                          # 个人知识与声纹资产库（兼容 Obsidian / nanobot / Claude Code）
    ├── SOUL.md & USER.md           # 助手低打扰性格边界与个人画像
    ├── AGENTS.md                   # 全局目录规范与 Ingest/Query/Lint 契约
    ├── craft/voice/                # my-oral-style.md（四维声纹）+ golden-pairs.md（原声对照）
    ├── writing/                    # 子域写作规范 writing/AGENTS.md 与生成的口播脚本
    ├── sources/                    # [只读归档层] 历史口播原稿与外部收藏文章
    ├── ideas/                      # [人工原创保护区] 代码级禁止 AI 自动写入，保护个人灵感纯度
    ├── reflections/principles.md   # 个人原则库（支持定时用本人原话自我提醒）
    └── skills/                     # 标准 SKILL.md 技能包（oral-script-writer / wiki-ops / life-concierge）
```

## 隐私建议

若计划将本代码仓库设为 GitHub **Public** 公开仓库，建议将 `vault/` 拆分为你个人的 **Private** 私有 Git 子模块（或将个人真实文稿放入已被 `.gitignore` 忽略的 `vault/private/`），实现「通用引擎开源复用、个人记忆与未发口播稿绝对私密」。
