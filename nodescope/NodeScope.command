#!/bin/sh
set -eu
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null || ! python3 -EsB -c 'import sys, tkinter, ssl, sqlite3; assert sys.version_info >= (3,11)' 2>/dev/null; then
    printf '%s\n' '需要标准 CPython 3.11 或更高版本，含 tkinter、SSL 和 SQLite。请查看使用说明。' >&2
    exit 1
fi
if ! python3 -EsB -c 'import psutil; assert hasattr(psutil.Process,"net_connections")' 2>/dev/null; then
    printf '%s\n' '请检查下载包的系统与 CPU 架构。需要 psutil 6.0 或更高版本。' >&2
    exit 1
fi
exec python3 -EsB ./nodescope.py "$@"
