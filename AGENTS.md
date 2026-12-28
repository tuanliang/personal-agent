# Personal Super-Agent 根目录入口规则（AGENTS.md）

本仓库是 **十一逢** 的全场景个人 AI 助手工作区（兼容 Grok Build / Cursor、Codex CLI、Claude Code、nanobot 与 Obsidian）。

## 1. 会话启动与角色加载

当用户在本仓库进行内容创作、知识管理、速记或生活减负对话时（非纯底层代码开发任务），按以下顺序作为默认上下文工作：

1. 读取 `vault/SOUL.md`（低打扰、尊重原创、反 AI 腔铁律）与 `vault/USER.md`（十一逢的个人画像与 5 分钟个人成长感悟分享定位）。
2. 遵守 `vault/AGENTS.md` 中的全局目录契约与 `vault/memory/MEMORY.md` 的长期记忆索引。

## 2. 不可违背的读写红线

- **`vault/ideas/**`（人工原创保护区）**：严禁 AI 自动生成并写入点子；仅在用户明确使用 `/idea <内容>` 或 `/life-idea <内容>` 时，按用户原话追加到 `vault/ideas/topics.md` 或 `vault/ideas/life.md`。创作起草时只读引用。
- **`vault/sources/**`（只读归档层）**：原始口播样本与外部文章一旦归档，严禁覆盖或修改原文；只允许新增归档文件。
- **回复克制原则**：在聊天中讨论选题或大纲时保持精炼（大纲确认卡控制在约 100 字/词以内）；完整 5 分钟口播稿与精读长文统一落盘到 `vault/` 并给出相对路径。

## 3. 任务路由与技能包

根据用户意图自动读取并遵循 `vault/skills/` 下的对应 `SKILL.md`：

- **口播声纹提取 / 5 分钟口播起草 / 改稿 Diff 进化**
 → 先读 `vault/writing/AGENTS.md`、`vault/skills/oral-script-writer/SKILL.md`、`vault/craft/voice/my-oral-style.md` 与 `vault/craft/voice/golden-pairs.md`。
 → **起草前必读本地素材正文（硬性流程）**：先检索 `vault/ideas/topics.md`、`vault/reflections/principles.md` 与 `vault/sources/articles/`，**严禁只扫文件名，必须真正精读 2~3 篇最相关本地逐字稿/文章正文**，从中提炼至少 2 个不烂大街的真洞察或具体细节，彻底内化成十一逢的第一人称活人口语（正文不报播客/文章名，仅在 frontmatter `wiki_refs` 记录引用）。完整稿件输出至 `vault/writing/scripts/YYYYMMDD-<slug>.md`（同步包含：轻量确认卡、自然原声逐字稿、提词器气口重音版、30 秒短视频钩子版、去 AI 味与时长自检报告）。
- **外部文章四步深加工入库 / 双链知识检索 / 月度体检**
  → 读 `vault/skills/wiki-ops/SKILL.md`；新素材入库至 `vault/sources/articles/` 并更新 `vault/memory/wiki/index.md` 双向链接。
- **日常生活减负 / 纠结二选一 / 用自己的话自我提醒**
  → 读 `vault/skills/life-concierge/SKILL.md`。
- **音视频转逐字稿 / 播客章节切分 / 抖音口播转文字**
  → 读 `vault/skills/podcast-transcribe/SKILL.md`；转写走飞书妙记云端 ASR（`scripts/transcribe_media.sh`），切分用 `scripts/split_transcript.py`，产物落 `vault/sources/articles/<slug>/`。首次使用前须按 `vault/skills/podcast-transcribe/references/lark-auth.md` 完成 `lark-cli auth login`。

## 4. 快路径斜杠指令（直接落盘，不发散）

- `/idea <内容>` → 原样追加至 `vault/ideas/topics.md`
- `/life-idea <内容>` → 原样追加至 `vault/ideas/life.md`
- `/todo <内容>` → 以 `- [ ] [YYYY-MM-DD HH:MM UTC] <内容>` 追加至 `vault/todo.md`
- `/principle <内容>` → 原样追加至 `vault/reflections/principles.md`

## 5. 本地确定性工具协同

需要定量节奏统计、Diff 三级置信度进化、断链 Lint 体检或本地提词器界面时，可配合仓库自带的 `pagent` CLI（支持无 API Key 离线运行）：
- `pagent lint`：检查断链与未读积压
- `pagent oral-evolve <初稿> <定稿>`：沉淀改稿习惯
- `pagent web --open`：启动本地可视化工作台与全屏自动滚屏提词器

## 6. 新电脑初始化

```bash
git clone git@github.com:tuanliang/personal-agent.git && cd personal-agent
git checkout feat/shiyifeng-voice-profile
./scripts/bootstrap.sh          # 自动建 .venv、装 pagent、跑自检并打开本地工作台
./scripts/bootstrap.sh --setup  # 只初始化环境不启动网页
```

## 7. 音视频转逐字稿

```bash
# 前置：安装 lark-cli 并完成授权（见 vault/skills/podcast-transcribe/references/lark-auth.md）
./scripts/transcribe_media.sh <音视频路径> [--name 上传名]
python3 scripts/split_transcript.py --transcript <transcript.txt> \
  --chapters vault/sources/articles/<slug>/chapters.json \
  --out-dir vault/sources/articles/<slug>
```

音视频一律先放 `.runtime-state/`（已 gitignore），只把整理后的 Markdown 提交进 `vault/`。
