#!/usr/bin/env bash
# Personal Super-Agent 新电脑一键初始化与启动脚本（macOS / Linux）
# 用法：
#   ./scripts/bootstrap.sh            # 初始化虚拟环境、安装依赖并启动本地工作台
#   ./scripts/bootstrap.sh --setup    # 仅初始化环境与跑自检测试，不启动网页
#   ./scripts/bootstrap.sh --no-open  # 启动网页但不自动弹出浏览器

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

MODE="web"
OPEN_FLAG="--open"
for arg in "$@"; do
  case "$arg" in
    --setup) MODE="setup" ;;
    --no-open) OPEN_FLAG="" ;;
    -h|--help)
      echo "用法: ./scripts/bootstrap.sh [--setup | --no-open]"
      echo "  (无参数)   初始化 Python 3.11+ 虚拟环境、安装 pagent 并打开本地 Web 工作台"
      echo "  --setup    仅初始化环境并运行单元测试"
      echo "  --no-open  启动本地 Web 工作台，但不自动打开浏览器"
      exit 0
      ;;
  esac
done

pick_python() {
  for cand in python3.13 python3.12 python3.11 python3; do
    if command -v "$cand" >/dev/null 2>&1; then
      if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
        command -v "$cand"
        return 0
      fi
    fi
  done
  return 1
}

echo "[1/4] 检查 Python 3.11+ 环境..."
if ! PY_BIN="$(pick_python)"; then
  echo "未找到 Python 3.11+。请先安装："
  echo "  macOS (Homebrew): brew install python@3.12"
  echo "  或安装 uv:        curl -LsSf https://astral.sh/uv/install.sh | sh && uv python install 3.12"
  exit 1
fi
echo "      使用解释器: $PY_BIN ($("$PY_BIN" --version))"

echo "[2/4] 准备本地虚拟环境 .venv..."
if [ ! -x "$REPO_ROOT/.venv/bin/python" ]; then
  if command -v uv >/dev/null 2>&1; then
    uv venv --python "$PY_BIN" "$REPO_ROOT/.venv"
  else
    "$PY_BIN" -m venv "$REPO_ROOT/.venv"
  fi
fi

echo "[3/4] 安装/更新本地 pagent 命令..."
if [ ! -x "$REPO_ROOT/.venv/bin/pagent" ]; then
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$REPO_ROOT/.venv/bin/python" -e "$REPO_ROOT"
  else
    "$REPO_ROOT/.venv/bin/python" -m pip install -e "$REPO_ROOT"
  fi
else
  echo "      已检测到 .venv/bin/pagent，跳过重复安装。"
fi

echo "[4/4] 运行核心自检测试..."
"$REPO_ROOT/.venv/bin/python" -m unittest discover -s "$REPO_ROOT/tests" -q
echo "      自检通过！"

if [ "$MODE" = "setup" ]; then
  echo ""
  echo "环境已就绪。后续启动本地工作台："
  echo "  ./.venv/bin/pagent web --open"
  exit 0
fi

echo ""
echo "正在启动本地工作台（默认 http://127.0.0.1:8765）..."
if [ -n "$OPEN_FLAG" ]; then
  exec "$REPO_ROOT/.venv/bin/pagent" web --open
else
  exec "$REPO_ROOT/.venv/bin/pagent" web
fi
