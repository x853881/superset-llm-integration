#!/usr/bin/env bash
# frontend/node_modules is the container's own volume (Linux packages, not the host's), so install
# into it when it's empty or package-lock.json has changed since the last install.
set -euo pipefail

cd /repo/frontend
lock=$(sha256sum package-lock.json | cut -d' ' -f1)
if [ "$(cat node_modules/.installed-lock 2> /dev/null)" != "$lock" ]; then
  npm ci --no-audit --no-fund
  echo "$lock" > node_modules/.installed-lock
fi

cd /repo
exec python /usr/local/bin/dev.py
