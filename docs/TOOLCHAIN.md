# 工具链与技能清单（换电脑必读）

本文件记录本仓库依赖的外部 CLI / Skill / 环境，以及新电脑上的恢复步骤。**所有流程都可由脚本复现，不依赖某台机器的临时状态。**

## 一、运行时依赖

| 组件 | 用途 | 安装 | 是否必需 |
|---|---|---|---|
| Python 3.11+ | 运行 `pagent` 与全部脚本 | `brew install python@3.12` 或 `uv python install 3.12` | 必需 |
| `pagent`（本仓库包） | 本地 Web 工作台、声纹统计、Diff 进化、Lint | `./scripts/bootstrap.sh --setup` 自动 `pip install -e .` | 必需 |
| `lark-cli`（飞书官方 CLI） | 音视频转写、妙记、云空间上传 | 见下方「安装 lark-cli」 | 仅转写功能需要 |
| Obsidian（可选） | 打开 `vault/` 看双链图谱 | 官网下载 | 可选 |

## 二、仓库自带的 Skill

| Skill | 路径 | 触发场景 |
|---|---|---|
| `oral-script-writer` | `vault/skills/oral-script-writer/SKILL.md` | 提取声纹、写 5 分钟口播、改稿 Diff 进化 |
| `wiki-ops` | `vault/skills/wiki-ops/SKILL.md` | 外部文章四步入库、双链检索、月度 Lint |
| `life-concierge` | `vault/skills/life-concierge/SKILL.md` | 日常纠结二选一、投机预备、用自己原则劝自己 |
| `podcast-transcribe` | `vault/skills/podcast-transcribe/SKILL.md` | 音视频转逐字稿、播客章节切分、抖音口播转文字 |

> 这三个 + 一个 skill 都遵循标准 `SKILL.md` 规范，Claude Code / Codex CLI / Cursor 均可直接识别。

## 三、仓库自带的脚本

| 脚本 | 作用 |
|---|---|
| `scripts/bootstrap.sh` | 一键初始化：找 Python 3.11+、建 `.venv`、装 `pagent`、跑自检、启动本地工作台 |
| `scripts/transcribe_media.sh` | 音视频 → 飞书云空间 → 妙记 → 逐字稿（云端 ASR） |
| `scripts/split_transcript.py` | 逐字稿按章节 JSON 时间轴切分成独立 Markdown |
| `scripts/batch_transcribe.sh` | 清单驱动批量转写，可重复执行、自动跳过已完成 |

云端执行流程见 [CLOUD_TRANSCRIBE.md](CLOUD_TRANSCRIBE.md)。

## 四、安装 lark-cli

```bash
npm install -g @larksuite/cli
lark-cli --version
```

首次配置（生成二维码扫码授权）：

```bash
lark-cli config init --new
```

## 五、转写所需权限

```bash
lark-cli auth login \
  --scope "drive:file:upload" \
  --scope "minutes:minutes.upload:write" \
  --scope "minutes:minutes.artifacts:read" \
  --scope "minutes:minutes.basic:read" \
  --no-wait --json
```

拿到 `verification_url` 扫码后：

```bash
lark-cli auth login --device-code <device_code>
```

检查登录态：

```bash
lark-cli auth status --json --verify
```

## 六、新电脑完整恢复步骤

```bash
# 1. 拉代码
git clone git@github.com:tuanliang/personal-agent.git
cd personal-agent
git checkout feat/shiyifeng-voice-profile

# 2. 初始化 Python 环境（自动装 pagent + 跑测试）
./scripts/bootstrap.sh --setup

# 3. 启动本地工作台
./.venv/bin/pagent web --open

# 4.（可选）如需转写功能，安装并授权 lark-cli
npm install -g @larksuite/cli
lark-cli config init --new
lark-cli auth login --scope "minutes:minutes.upload:write" --scope "drive:file:upload" --scope "minutes:minutes.artifacts:read" --no-wait --json
# 扫码后：lark-cli auth login --device-code <device_code>
```

## 七、不进 Git 的内容（每台机器各自配置）

| 内容 | 位置 | 说明 |
|---|---|---|
| API Key | `config/agent.local.json` | 网页里填，已被 gitignore |
| Python 虚拟环境 | `.venv/` | 由 `bootstrap.sh` 重建 |
| 音视频与原始逐字稿 | `.runtime-state/` | 已被 gitignore |
| Codex 全局配置 | `~/.codex/config.toml` | 系统用户目录，与仓库无关 |
| lark-cli 登录态 | `~/.lark-cli/` | 每台机器各自授权 |
