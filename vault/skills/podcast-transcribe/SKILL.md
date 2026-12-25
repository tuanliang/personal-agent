---
name: podcast-transcribe
description: 把本地音视频（播客、抖音口播、录音）转成完整逐字稿并按章节切分归档进 vault。当用户说「转写这个音频」「把这期播客转成文字」「提取播客文稿」「按章节切分逐字稿」「抖音视频转文稿」时使用。转写走飞书妙记云端 ASR，切分与落盘在本机完成。
metadata:
  requires:
    bins: ["lark-cli"]
    scripts: ["scripts/transcribe_media.sh", "scripts/split_transcript.py"]
---

# 音视频转逐字稿与章节切分（Podcast Transcribe）

把本地音视频变成 `vault/` 里可检索、可双链引用的完整逐字稿。**转写用飞书妙记云端 ASR，切分落盘在本机。**

## 为什么走飞书妙记而不是本地 whisper

- 中文长音频（90 分钟以上）识别质量稳定，自带说话人分离与时间戳。
- 不占本机算力，不需要下载模型权重。
- 产物（总结 / 章节 / 逐字稿）都能通过 `lark-cli` 结构化取回。
- 前提：`lark-cli` 已 `auth login` 且具备 `minutes:minutes.upload:write`、`minutes:minutes.artifacts:read`、`drive:file:upload` 权限。

## 前置检查

```bash
# 1. 确认 lark-cli 存在且用户身份可用
lark-cli auth status --json --verify   # 需要 identities.user.status 可用

# 2. 若缺少权限，按最小 scope 授权（详见 vault/skills/podcast-transcribe/references/lark-auth.md）
lark-cli auth login --scope "minutes:minutes.upload:write" --no-wait --json
```

## 一键流程

```bash
# 把音频/视频转成逐字稿（自动上传 → 妙记 → 拉取 transcript）
./scripts/transcribe_media.sh <本地音视频路径> [--name 自定义名称] [--out-dir 输出目录]

# 拿到逐字稿后按章节切分（章节定义放在 JSON 里）
python3 scripts/split_transcript.py \
  --transcript <transcript.txt> \
  --chapters <chapters.json> \
  --out-dir vault/sources/articles/<slug> \
  --meta meta.json
```

## 手动分步（需要精细控制时）

```bash
# ① 上传到飞书云空间拿 file_token
lark-cli drive +upload --as user --file ./audio.m4a --name "episode.m4a" --format json

# ② file_token -> 妙记
lark-cli minutes +upload --as user --file-token <file_token> --format json

# ③ 等生成完并拉逐字稿（--wait-ready 会自动轮询，90 分钟音频约 5~10 分钟）
lark-cli minutes +detail --as user --minute-tokens <minute_token> \
  --wait-ready --transcript --chapter --summary \
  --overwrite --output-dir ./.runtime-state/minutes --format json
```

## 关键约束

1. **音频先复制进 `.runtime-state/`**（已在 `.gitignore` 中），绝不要把音视频提交进 Git。
2. **飞书云空间上传的是你的私有文件**；确认用户同意后再上传。
3. `minutes +detail` 必须显式传产物 flag（`--transcript` / `--chapter` / `--summary`），否则只返回基础信息。
4. 逐字稿默认落盘到 `./minutes/<token>/transcript.txt`，用 `--output-dir` 可改到 `.runtime-state/minutes/`。
5. 章节切分**以官方 shownotes 的时间轴为准**，不要自行臆造章节边界；没有官方时间轴时按 5~10 分钟等分并在 frontmatter 标注 `chapter_source: auto`。

## 切分产物规范

每个章节文件写入 `vault/sources/articles/<slug>/`，frontmatter 固定包含：

```yaml
---
type: podcast-chapter
title: <章节标题>
source: <节目名 / 期号>
episode_url: <原链接>
module: <所属模块>
time_range: 00:12:00 - 00:20:00
chapter_index: 03/16
speakers: [说话人A, 说话人B]
status: unread
tags: [逐字稿, ...]
ingested_at: YYYY-MM-DD
---
```

同时生成 `00-full-transcript.md`（完整全文，便于通读），并在 `vault/memory/wiki/index.md` 的「播客完整逐字稿」分组登记双链。

## 从各平台拿到本地音频

| 来源 | 取法 |
|---|---|
| 小宇宙（macOS 桌面端） | `~/Library/Containers/app.podcast.cosmos/Data/Documents/AudioFile/<uid>/<episodeId>*.m4a`；或 `Data/Documents/io.iftech.audioplayer.cache/origin-*.m4a` |
| 抖音 / B 站 | 用下载工具存到 `~/Downloads`，再复制进 `.runtime-state/` |
| 自有录音 | 直接复制进 `.runtime-state/` |

> macOS 会对 `~/Library/Containers/` 做 TCC 隐私保护，外部进程可能读不到。让用户在自己终端里 `cp` 到 `.runtime-state/` 即可。

## 参考

- [references/lark-auth.md](references/lark-auth.md) — 飞书授权与权限排错
- [references/chapters-example.json](references/chapters-example.json) — 章节定义文件格式示例
