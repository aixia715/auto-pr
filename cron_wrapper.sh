#!/usr/bin/env bash
# cron 最小环境通常缺 nvm 的 PATH。这里显式补上 node/claude/gh 的路径再运行。
set -euo pipefail

# nvm 安装的 node(按需调整版本路径)
export PATH="$HOME/.nvm/versions/node/v24.15.0/bin:/usr/local/bin:/usr/bin:/bin:$PATH"

REPO_DIR="$HOME/code/auto-pr"
LOG_DIR="$REPO_DIR/logs"
mkdir -p "$LOG_DIR"

cd "$REPO_DIR"
python3 run.py >> "$LOG_DIR/cron-$(date +%F).log" 2>&1
