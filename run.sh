#!/bin/bash
# Start the bubble, creating its virtual environment on first use.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  python3.12 -m venv .venv && .venv/bin/pip install -q -r requirements.txt || exit 1
fi
exec .venv/bin/python bubble.py "$@"
