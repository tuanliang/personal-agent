# Personal Super-Agent — 全场景个人 AI 助手（含本地可视化工作台、口播声纹引擎 & LLM-Wiki）

一套不局限于工作场景、覆盖日常口播创作、阅读沉淀与生活减负的开源个人助手仓库。内置**零前端构建依赖的本地 Web 工作台**（断网亦可秒开），核心架构融合三部分：

1. **个人风格口播与多平台创作引擎（Oral Studio）**：上传历史口播文稿或参考文档 -> 自动提取**四维个人表达声纹**（叙事钩子、句长呼吸感、自然口头连接词、反 AI 套话黑名单）与黄金对照样本 -> 输入任意新主题即可生成**自然逐字稿 + 提词器气口重音版 + 30 秒短视频钩子版**，内置**全屏自动滚屏提词器**，并支持在网页上顺手改稿后一键 **Diff 反哺进化**。
2. **Karpathy `LLM-Wiki` 纯文本双链知识库**：零向量数据库依赖，纯 Markdown + `[[wikilink]]` 双向链接 + Obsidian 直连。内置「四步深加工入库（`Ingest`）」「双向反向链接（Backlinks）浏览」「月度盲区镜像体检（`Lint`）」以及代码级强制保护的 **`ideas/` 人工原创保护区**。
3. **DeepSeek `Super-agent` 双层低打扰运行时**：常驻轻量 **Router 层**（维护全局连续记忆、强制即时通讯单次回复 `<=100` 词）+ 异步隔离 **Worker 工单层** + **Fast-Path 快路径过滤与话题订阅直通**。同时兼容 **[HKUDS/nanobot](https://github.com/HKUDS/nanobot)**、**OpenClaw** 与 **Claude Code**。

---

## 方式一：启动本地可视化前端工作台（推荐，零 Node/NPM 依赖）

只需 Python 3.11+，无需安装 `node_modules` 或打包前端，一行命令启动本地桌面级工作台：

```bash
# 1. 安装本地包
pip install -e .

# 2. 一键启动本地 Web 工作台并自动打开浏览器（默认 http://127.0.0.1:8765）
pagent web --open
```

打开浏览器后即可直接使用四大模块：
- **口播创作台**：拖拽/导入 `.md/.txt` 样本提炼声纹、在线编辑声纹规则、输入主题生成三版本口播稿、一键开启**全屏大字自动滚屏提词器**、在线润色定稿并回写声纹库。
- **全双工对话与工单台**：直观体验 `/idea`、`/todo`、`/principle` 零模型开销快路径直存、隔离 Worker 工单创建、点击工单切换 **Thread 订阅直通续办**，以及主动唤醒（「未读收藏洞察带回」「用自己的话劝自己」）。
- **双链知识库与速记**：浏览 `vault/` 全目录 Markdown、点击 `[[双链节点]]` 与反向链接（Backlinks）自由跳转、直接勾选 `todo.md` 待办、导入外部长文执行四步深加工、运行可视化月度 `Lint` 体检。
- **模型与系统设置**：一键切换 DeepSeek / OpenRouter / OpenAI / 本地 Ollama 预设，密钥安全保存在已被 `.gitignore` 排除的 `config/agent.local.json`，支持一键连通性测试与亮/暗主题切换。

---

## 方式二：命令行快捷操作（CLI）

```bash
# 上传历史口播稿提取个人声纹（--role self 代表本人原稿，reference 代表外部对标稿）
pagent oral-ingest ./vault/sources/oral-samples/sample-01-starter.md --title "为什么记录工具越复杂越坚持不下去" --role self

# 给出任意新主题生成多版本口播稿
pagent oral-draft "为什么普通人搭个人助手别一上来就搞向量数据库" --minutes 2.5

# 对比初稿与修改定稿，自动晋升个人风格规则（emerging -> established -> validated）
pagent oral-evolve ./vault/writing/scripts/<初稿>.md ./<你的定稿>.md

# 随手记灵感、原则或待办 / 外部文章四步入库 / 月度体检
pagent capture idea-topic "聊一期：为什么下班后越刷短视频越累"
pagent ingest-article ./some-article.md --title "某篇深度长文"
pagent nudge unread
pagent lint
```

---

## 接入微信 / 飞书 / Telegram / Obsidian 多端协同

1. **Obsidian 双链同步**：在 Obsidian 中选择 `Open folder as vault` 打开仓库内的 `./vault` 目录，与本地前端工作台实时共享同一份纯文本 Markdown 数据。
2. **挂载 `nanobot` 多渠道聊天网关**：
   ```bash
   pip install -e ".[gateway]"
   cp config/nanobot.example.json config/nanobot.local.json
   nanobot gateway --config ./config/nanobot.local.json --workspace ./vault
   ```

---

## 仓库目录结构

```text
.
├── config/                         # 配置模板（本地保存至 config/agent.local.json，已 gitignore）
├── docs/TOOLCHAIN.md               # 工具链与 Skill 清单（换电脑必读）
├── scripts/                        # 一键脚本：bootstrap / transcribe_media / split_transcript
├── web/                            # 本地可视化前端工作台（零外部 CDN 阻断依赖，断网秒开）
│   ├── index.html                  # 四大核心视图与全屏提词器结构
│   ├── styles.css                  # 亮/暗双主题桌面工作台样式系统
│   └── app.js                      # 前端状态管理、双链渲染与 API 交互逻辑
├── src/personal_agent/
│   ├── settings.py                 # 本地模型与策略配置持久化管理
│   ├── llm.py                      # OpenAI 兼容模型客户端（含离线回退与连通性诊断）
│   ├── oral/                       # 个人风格口播核心引擎（profiler / writer / evolver）
│   ├── wiki/                       # Karpathy LLM-Wiki 引擎与代码级读写权限守卫
│   ├── runtime/                    # Super-agent 双层路由、订阅直通与 Watchdog
│   ├── web/server.py               # 多线程本地 HTTP JSON API 与静态资源服务
│   └── cli.py                      # pagent 命令行入口（含 pagent web）
├── tests/                          # 核心引擎与 Web HTTP API 自动化单元测试
└── vault/                          # 个人知识与声纹资产库（兼容 Obsidian / nanobot / Claude Code）
    ├── SOUL.md & USER.md           # 助手低打扰性格边界与个人画像
    ├── AGENTS.md                   # 全局目录规范与 Ingest/Query/Lint 契约
    ├── craft/voice/                # my-oral-style.md（四维声纹）+ golden-pairs.md（原声对照）
    ├── writing/                    # 子域写作规范 writing/AGENTS.md 与生成的口播脚本
    ├── sources/                    # [只读归档层] 历史口播原稿与外部收藏文章
    ├── ideas/                      # [人工保护区] 代码级禁止 AI 自动写入，保护个人灵感纯度
    ├── reflections/principles.md   # 个人原则库（支持定时用本人原话自我提醒）
    └── skills/                     # 标准 SKILL.md 技能包（oral-script-writer / wiki-ops / life-concierge）
```
