#!/usr/bin/env bash
# Bundles the plugin from the repo as it is now into /bundle, for the eval Superset to load. Works on
# a copy, so it never touches the repo's dist/, which dev's watcher owns.
set -euo pipefail

find /work -mindepth 1 -maxdepth 1 ! -name frontend -exec rm -rf {} +
find /work/frontend -mindepth 1 -maxdepth 1 ! -name node_modules -exec rm -rf {} +
tar -C /src -cf - \
  --exclude=./frontend/node_modules --exclude=./frontend/dist \
  --exclude=__pycache__ --exclude=.pytest_cache --exclude='*.egg-info' \
  ./extension.json ./frontend ./backend | tar -C /work -xf -

cd /work/frontend
lock=$(sha256sum package-lock.json | cut -d' ' -f1)
if [ "$(cat node_modules/.installed-lock 2> /dev/null)" != "$lock" ]; then
  npm ci --no-audit --no-fund
  echo "$lock" > node_modules/.installed-lock
fi

cd /work
rm -f /bundle/*.supx
superset-extensions bundle -o /bundle
