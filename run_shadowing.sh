#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
echo "🚀 Đang khởi động Menschen Shadowing Web tại http://127.0.0.1:5050 ..."
./.venv/bin/python shadowing_app.py
