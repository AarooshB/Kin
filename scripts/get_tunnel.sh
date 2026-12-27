#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .runtime
cd .runtime
curl --fail --location --retry 3 --silent --show-error -o cloudflared.tgz https://github.com/cloudflare/cloudflared/releases/download/2026.12.2/cloudflared-darwin-arm64.tgz
echo '9a01239dc2fbdb1af4b7ea7230db612069ae2e6a2ca4466ee70e18b04b7156e3  cloudflared.tgz' | shasum -a 256 --check
tar -xzf cloudflared.tgz cloudflared
./cloudflared --version
