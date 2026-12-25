# 在云空间（云电脑 / Devbox）上跑转写

本机 macOS 读不到小宇宙沙箱目录、也不想占用本地算力时，可以把转写全部放到云端跑。本文档记录已验证可用的完整流程。

## 一、连接云空间

你的 `~/.ssh/config` 里已经配好了别名，直接连：

```bash
ssh tmates          # 或 ssh tm-shiyi
```

已验证的远端环境（2026-12-25）：

| 项目 | 状态 |
|---|---|
| 系统 | Debian Linux x86_64 |
| Python | 3.12.13 |
| git / node / npm | 已装 |
| `lark-cli` | 已装，**身份由环境变量提供**（`tokenStatus: ready`，无需 `auth login`） |
| `ffmpeg` | 已装（`/usr/bin/ffmpeg`） |
| 磁盘 | 289G 可用 |

> **关键点**：云端 `lark-cli` 的凭据是「外部注入」的，`lark-cli auth status` 会报
> `credentials are provided externally`。这是正常的，直接用 `lark-cli whoami` 确认
> `tokenStatus: ready` 即可，**不要**在云端执行 `auth login`。

## 二、初始化仓库

```bash
ssh tmates
mkdir -p ~/personal-agent && cd ~/personal-agent
git init -q
git remote add origin https://github.com/tuanliang/personal-agent.git
git fetch origin feat/shiyifeng-voice-profile
git checkout -B feat/shiyifeng-voice-profile origin/feat/shiyifeng-voice-profile
```

## 三、把音频传到云端

音频不进 Git（`.runtime-state/` 已忽略），用 `scp` 直传：

```bash
# 从本机执行（不是 ssh 进去之后）
mkdir -p /tmp/podcasts
scp ~/path/to/audio1.m4a ~/path/to/audio2.m4a tmates:~/personal-agent/.runtime-state/podcasts/

# 或者整目录
scp -r ~/Downloads/podcasts tmates:~/personal-agent/.runtime-state/podcasts/
```

如果本机音频还在小宇宙沙箱里（macOS TCC 限制），先在本机复制出来：

```bash
mkdir -p ~/Downloads/podcasts
find ~/Library/Containers/app.podcast.cosmos/Data -type f -size +1M \
  \( -name '*.m4a' -o -name '*.mp3' \) \
  -exec cp {} ~/Downloads/podcasts/ \;
```

## 四、在云端跑转写

### 方式 A：单期

```bash
ssh tmates
cd ~/personal-agent
mkdir -p .runtime-state/podcasts .runtime-state/minutes

./scripts/transcribe_media.sh .runtime-state/podcasts/xxx.m4a --name ep-xxx
```

### 方式 B：批量（推荐）

先写清单 `.runtime-state/episodes.tsv`（Tab 分隔，4 列）：

```
音频文件名<TAB>slug<TAB>标题<TAB>小宇宙链接
```

然后：

```bash
cd ~/personal-agent
./scripts/batch_transcribe.sh .runtime-state/episodes.tsv
```

脚本会自动：上传飞书云空间 → 生成妙记 → 等待转写 → 下载逐字稿 → 写入
`vault/sources/articles/<slug>/00-full-transcript.md`。已存在逐字稿的期号会自动跳过，可重复执行。

### 后台长跑（防断连）

11 期约需 30~60 分钟，建议用 `tmux` 或 `nohup`：

```bash
# tmux（推荐，可断线重连查看）
tmux new -s transcribe
./scripts/batch_transcribe.sh .runtime-state/episodes.tsv
# Ctrl+B 然后 D 脱离；下次 ssh 回来 tmux attach -t transcribe

# 或 nohup
nohup ./scripts/batch_transcribe.sh .runtime-state/episodes.tsv > .runtime-state/batch.out 2>&1 &
tail -f .runtime-state/batch-transcribe.log
```

## 五、把结果拉回本机

```bash
# 从本机执行
cd ~/Desktop/project/shiyi/personal-agent
scp -r tmates:~/personal-agent/vault/sources/articles ./vault/sources/
```

或者直接在云端提交推送，本机再 `git pull`：

```bash
# 云端
cd ~/personal-agent
git add vault/sources/articles
git commit -m "feat: add podcast transcripts"
git push origin feat/shiyifeng-voice-profile

# 本机
git pull origin feat/shiyifeng-voice-profile
```

> 云端推送到 GitHub 需要配置凭据（SSH key 或 token）。如果云端没有，就用 `scp` 拉回本机再提交。

## 六、注意事项

1. **音频会进入飞书云端**，属于你个人空间，注意不要传敏感内容。
2. 云端 `lark-cli` 凭据失效时会返回 `tokenStatus` 非 ready，此时需要联系环境管理员或换回本机跑。
3. 转写时长参考：24 分钟音频约 3 分钟；40 分钟音频约 4~5 分钟；111 分钟音频约 6 分钟。
4. 云端跑完后 `.runtime-state/` 里的音频可以删掉省空间，逐字稿已经落进 `vault/`。
