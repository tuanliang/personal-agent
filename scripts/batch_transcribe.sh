#!/usr/bin/env bash
# 批量把本地播客音频转成逐字稿（飞书妙记云端 ASR），并按节目归档进 vault。
#
# 用法：
#   ./scripts/batch_transcribe.sh <episodes.tsv>
#
# episodes.tsv 每行：<音频文件名>\t<slug>\t<节目标题>\t<小宇宙链接>
# 音频文件需放在 .runtime-state/podcasts/ 下。

set -uo pipefail

MANIFEST="${1:-}"
PODCAST_DIR=".runtime-state/podcasts"
WORK_DIR=".runtime-state/minutes"
OUT_ROOT="vault/sources/articles"
LOG=".runtime-state/batch-transcribe.log"

if [ -z "$MANIFEST" ] || [ ! -f "$MANIFEST" ]; then
  echo "用法: $0 <episodes.tsv>" >&2
  exit 1
fi
if ! command -v lark-cli >/dev/null 2>&1; then
  echo "未安装 lark-cli" >&2
  exit 1
fi

mkdir -p "$WORK_DIR" "$OUT_ROOT"
export LARKSUITE_CLI_NO_UPDATE_NOTIFIER=1 LARKSUITE_CLI_NO_SKILLS_NOTIFIER=1

log() { echo "[$(date '+%H:%M:%S')] $*" | tee -a "$LOG"; }

TOTAL=0
DONE=0
FAILED=0

while IFS=$'\t' read -r fname slug title url; do
  [ -z "${fname:-}" ] && continue
  case "$fname" in \#*) continue ;; esac
  TOTAL=$((TOTAL + 1))

  SRC="$PODCAST_DIR/$fname"
  if [ ! -f "$SRC" ]; then
    log "SKIP  ${fname} (文件不存在)"
    FAILED=$((FAILED + 1))
    continue
  fi

  OUT_DIR="$OUT_ROOT/$slug"
  if [ -f "$OUT_DIR/00-full-transcript.md" ]; then
    log "SKIP  $slug（已存在逐字稿）"
    DONE=$((DONE + 1))
    continue
  fi

  log "===== 开始 $slug ：$title ====="

  log "  上传 $fname"
  UPLOAD_JSON="$(lark-cli drive +upload --as user --file "$SRC" --name "$slug.m4a" --format json 2>>"$LOG")"
  FILE_TOKEN="$(printf '%s' "$UPLOAD_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("data",{}).get("file_token",""))' 2>/dev/null)"
  if [ -z "$FILE_TOKEN" ]; then
    log "  ERROR 上传失败"
    FAILED=$((FAILED + 1))
    continue
  fi

  log "  生成妙记"
  MINUTE_JSON="$(lark-cli minutes +upload --as user --file-token "$FILE_TOKEN" --format json 2>>"$LOG")"
  MINUTE_TOKEN="$(printf '%s' "$MINUTE_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("data",{}).get("minute_token",""))' 2>/dev/null)"
  if [ -z "$MINUTE_TOKEN" ]; then
    log "  ERROR 妙记生成失败"
    FAILED=$((FAILED + 1))
    continue
  fi

  log "  等待转写 minute_token=${MINUTE_TOKEN} (可能需要数分钟)"
  lark-cli minutes +detail --as user --minute-tokens "$MINUTE_TOKEN" \
    --wait-ready --transcript --overwrite --output-dir "$WORK_DIR" --format json >>"$LOG" 2>&1

  TRANSCRIPT="$(find "$WORK_DIR" -name transcript.txt -newermt '-30 minutes' -path "*$MINUTE_TOKEN*" 2>/dev/null | head -1)"
  if [ -z "$TRANSCRIPT" ] || [ ! -f "$TRANSCRIPT" ]; then
    TRANSCRIPT="$(ls -t "$WORK_DIR"/*/transcript.txt 2>/dev/null | head -1)"
  fi
  if [ -z "$TRANSCRIPT" ] || [ ! -f "$TRANSCRIPT" ]; then
    log "  ERROR 未拿到逐字稿"
    FAILED=$((FAILED + 1))
    continue
  fi

  mkdir -p "$OUT_DIR"
  python3 - "$TRANSCRIPT" "$OUT_DIR" "$slug" "$title" "$url" "$MINUTE_TOKEN" <<'PY'
import sys
from pathlib import Path

src, out_dir, slug, title, url, token = sys.argv[1:7]
raw = Path(src).read_text(encoding="utf-8")
out = Path(out_dir) / "00-full-transcript.md"
out.write_text(
    "---\n"
    "type: podcast-transcript\n"
    f"title: {title} 完整逐字稿\n"
    f"source: 大麦哥的嘴替「麦克疯」\n"
    f"episode_url: {url}\n"
    f"minute_token: {token}\n"
    "status: unread\n"
    f"tags: [小宇宙, 大麦哥, 完整逐字稿, {slug}]\n"
    "---\n\n"
    f"# {title} 完整逐字稿\n\n"
    "> 转写来源：飞书妙记（自动语音识别，保留原始口语与语气助词，未做删减改写）\n\n"
    f"## 全文\n\n{raw}\n",
    encoding="utf-8",
)
print(f"    wrote {out} ({len(raw)} chars)")
PY

  DONE=$((DONE + 1))
  log "===== 完成 $slug ====="
done < "$MANIFEST"

log "汇总: 共 ${TOTAL} 期, 成功 ${DONE}, 失败 ${FAILED}"
