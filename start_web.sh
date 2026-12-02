#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if command -v py >/dev/null 2>&1; then
    PY=(py -3)
elif command -v python >/dev/null 2>&1; then
    PY=(python)
else
    echo "未找到 Python 3，请先安装并确保 py 或 python 在 PATH 中。" >&2
    exit 1
fi

exec "${PY[@]}" -m wowlog --web "$@"
