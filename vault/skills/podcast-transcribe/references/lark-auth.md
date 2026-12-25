# 飞书 CLI 授权与权限排错

本仓库的音视频转写依赖 `lark-cli`（飞书官方 CLI）。本文件记录授权方式与常见错误处理。

## 安装

```bash
# 详见 https://www.npmjs.com/package/@larksuite/cli 或官方文档
npm install -g @larksuite/cli
lark-cli --version
```

## 首次配置

```bash
# 会输出 verification_url，用飞书扫码授权
lark-cli config init --new
```

## 授权（本仓库需要的最小 scope）

```bash
# 转写链路需要的权限
lark-cli auth login \
  --scope "drive:file:upload" \
  --scope "minutes:minutes.upload:write" \
  --scope "minutes:minutes.artifacts:read" \
  --scope "minutes:minutes.basic:read" \
  --no-wait --json
```

拿到 `verification_url` 后浏览器/飞书扫码完成授权，再执行：

```bash
lark-cli auth login --device-code <device_code>
```

一次性全量授权（省事但不合最小权限原则）：

```bash
lark-cli auth login --domain all --no-wait --json
```

## 检查登录态

```bash
LARKSUITE_CLI_NO_UPDATE_NOTIFIER=1 LARKSUITE_CLI_NO_SKILLS_NOTIFIER=1 \
  lark-cli auth status --json --verify
```

关注字段：
- `identity`：当前生效身份（`user` / `bot`）
- `identities.user.status`：`ready` 表示可用
- `identities.user.scope`：已授权的 scope 列表

## 常见错误

| 现象 | 原因 | 处理 |
|---|---|---|
| `error.type=authorization, subtype=missing_scope` | 缺 scope | 用错误里的 `missing_scopes` 逐个 `auth login --scope` |
| `[2091005] permission deny` | 没有该妙记的阅读权限 | 找妙记 owner 申请，或确认用的是自己的文件 |
| `minute is still processing` | 妙记还在生成 | 加 `--wait-ready` 重试；90 分钟音频约 5~10 分钟 |
| `unsafe file path` | `--file` 传了绝对路径 | 只能传 cwd 下的相对路径 |
| `identity: bot` 但看不到用户资源 | 用了 bot 身份 | 加 `--as user` |

## 安全红线

- 不要把 `appSecret` / `accessToken` 打印到终端或写入仓库。
- 上传前确认用户同意（音视频会进入飞书云端）。
- 音视频与逐字稿原始文件放 `.runtime-state/`（已 gitignore），只把整理后的 Markdown 提交进 `vault/`。
