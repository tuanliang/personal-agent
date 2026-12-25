#!/usr/bin/env bash
# 音视频 -> 完整逐字稿（飞书妙记云端 ASR）
#
# 用法：
#   ./scripts/transcribe_media.sh <音视频路径> [--name 上传名] [--out-dir 输出目录]
#
# 流程：上传飞书云空间 -> 生成妙记 -> 等待生成 -> 拉取 transcript.txt
# 依赖：lark-cli 已 auth login，且具备 drive:file:upload / minutes:* 权限

set -euo pipefail

if [ $# -lt 1 ]; then
  echo "用法: $0 <音视频路径> [--name 上传名] [--out-dir 输出目录]" >&2
  exit 1
fi

SRC="$1"; shift
NAME=""
OUT_DIR="./.runtime-state/minutes"

while [ $# -gt 0 ]; do
  case "$1" in
    --name) NAME="$2"; shift 2 ;;
    --out-dir) OUT_DIR="$2"; shift 2 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 1 ;;
  esac
done

if [ ! -f "$SRC" ]; then
  echo "文件不存在: $SRC" >&2
  exit 1
fi
if ! command -v lark-cli >/dev/null 2>&1; then
  echo "未安装 lark-cli。请先安装并完成 auth login，见 vault/skills/podcast-transcribe/references/lark-auth.md" >&2
  exit 1
fi

[ -z "$NAME" ] && NAME="$(basename "$SRC")"
mkdir -p "$OUT_DIR"

export LARKSUITE_CLI_NO_UPDATE_NOTIFIER=1 LARKSUITE_CLI_NO_SKILLS_NOTIFIER=1

echo "[1/3] 上传到飞书云空间：$SRC"
UPLOAD_JSON="$(lark-cli drive +upload --as user --file "$SRC" --name "$NAME" --format json)"
FILE_TOKEN="$(printf '%s' "$UPLOAD_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["file_token"])')"
echo "      file_token = $FILE_TOKEN"

echo "[2/3] 生成飞书妙记"
MINUTE_JSON="$(lark-cli minutes +upload --as user --file-token "$FILE_TOKEN" --format json)"
MINUTE_TOKEN="$(printf '%s' "$MINUTE_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["minute_token"])')"
MINUTE_URL="$(printf '%s' "$MINUTE_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["minute_url"])')"
echo "      minute_token = $MINUTE_TOKEN"
echo "      minute_url   = $MINUTE_URL"

echo "[3/3] 等待转写完成并拉取逐字稿（长音频可能需数分钟）"
lark-cli minutes +detail --as user --minute-tokens "$MINUTE_TOKEN" \
  --wait-ready --transcript --chapter --summary \
  --overwrite --output-dir "$OUT_DIR" --format json \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d["data"]["minutes"][0]; print("      transcript =", m.get("artifacts",{}).get("transcript_file",""))'

echo ""
echo "完成。逐字稿路径在上方 transcript 一行。"
echo "下一步按章节切分：python3 scripts/split_transcript.py --transcript <文件> --chapters <章节.json> --out-dir vault/sources/articles/<slug>"
