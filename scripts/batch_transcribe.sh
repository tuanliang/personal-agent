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
OUT_ROOT="vault/sources/articles"
LOG=".runtime-state/batch-transcribe.log"

# lark-cli 的 --output-dir 只允许三类根目录：当前工作目录、/tmp、~/files。
# 云端 cwd 在 /root 下会被内置 denylist 拦截（/root 整体受保护），
# 而 macOS 的 $TMPDIR 指向 /var/folders/... 也不在允许范围内。
# 因此：cwd 位于 /root 下 -> 用 /tmp；否则用 cwd 内的相对目录。
case "$PWD" in
  /root|/root/*) WORK_DIR="/tmp/tmates-minutes" ;;
  *)             WORK_DIR="./.runtime-state/minutes" ;;
esac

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

  # 复用已有妙记：往期跑失败时妙记往往已经创建成功并完成转写，
  # 记录在 .runtime-state/minute-map.tsv（slug -> minute_token），避免重复上传和重复计费。
  MINUTE_MAP=".runtime-state/minute-map.tsv"
  touch "$MINUTE_MAP"
  MINUTE_TOKEN="$(awk -F'\t' -v s="$slug" '$1==s {print $2; exit}' "$MINUTE_MAP")"

  if [ -n "$MINUTE_TOKEN" ]; then
    log "  复用已有妙记 minute_token=${MINUTE_TOKEN}"
  else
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
    # 妙记一创建就立刻落盘记录，即使后续拉取逐字稿失败也能复用
    printf '%s\t%s\n' "$slug" "$MINUTE_TOKEN" >> "$MINUTE_MAP"
  fi

  log "  等待转写 minute_token=${MINUTE_TOKEN} (可能需要数分钟)"
  rm -rf "$WORK_DIR"/artifact-*"$MINUTE_TOKEN"* 2>/dev/null

  # 长音频的妙记元数据生成较慢，--wait-ready 有时会提前返回
  # "minute metadata is still being generated"。这里自行重试，最多等 20 分钟。
  TRANSCRIPT=""
  for attempt in $(seq 1 40); do
    lark-cli minutes +detail --as user --minute-tokens "$MINUTE_TOKEN" \
      --wait-ready --transcript --overwrite --output-dir "$WORK_DIR" --format json >>"$LOG" 2>&1 || true

    # 只认本次 minute_token 对应的产物目录，避免误取上一期的逐字稿
    TRANSCRIPT="$(ls -t "$WORK_DIR"/artifact-*"$MINUTE_TOKEN"/transcript.txt 2>/dev/null | head -1)"
    if [ -n "$TRANSCRIPT" ] && [ -s "$TRANSCRIPT" ]; then
      break
    fi
    TRANSCRIPT=""
    log "  妙记仍在生成，${attempt}/40 次重试（等待 30s）"
    sleep 30
  done

  if [ -z "$TRANSCRIPT" ] || [ ! -f "$TRANSCRIPT" ]; then
    log "  ERROR 未拿到逐字稿（minute_token=${MINUTE_TOKEN}）"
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
