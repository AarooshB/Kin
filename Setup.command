#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/bin:/bin:$PATH"
mkdir -p .runtime
if [[ ! -x .venv/bin/python ]]; then
    python3.11 -m venv .venv
fi
.venv/bin/python -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt
.venv/bin/python engine/assets.py
bash scripts/get_tunnel.sh
bash scripts/build.sh
open Kin.app
