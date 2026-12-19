#!/bin/sh
set -eu
cd "$(dirname "$0")"
# Finder 的 PATH 不一定包含独立安装的 Python。只在本次启动内选择解释器。
supports_tk() {
    "$1" -EsB -c 'import sys, tkinter, ssl, sqlite3; assert sys.version_info >= (3,11)' 2>/dev/null
}
python_cmd=python3
if [ -x ./runtime/bin/python3 ]; then
    python_cmd=./runtime/bin/python3
elif [ "$(uname -s)" = Darwin ]; then
    for candidate in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
        if [ -x "$candidate" ] && supports_tk "$candidate"; then
            python_cmd=$candidate
            break
        fi
    done
fi
if ! supports_tk "$python_cmd"; then
    printf '%s\n' '需要标准 CPython 3.11 或更高版本，含 tkinter、SSL 和 SQLite。请查看使用说明。' >&2
    exit 1
fi
if ! "$python_cmd" -EsB -c 'import psutil; assert hasattr(psutil.Process,"net_connections")' 2>/dev/null; then
    printf '%s\n' '请检查下载包的系统与 CPU 架构。需要 psutil 6.0 或更高版本。' >&2
    exit 1
fi
exec "$python_cmd" -EsB ./nodescope.py "$@"
