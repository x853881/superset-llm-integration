#!/usr/bin/env bash
# Builds the .supx, and fails if it came out without the panel's frontend.
#
# superset-extensions bundle prints "Frontend build failed" and carries on, writing a .supx with only
# the backend in it. Superset loads that and the panel never appears. This runs the same bundle, then
# deletes such a .supx and exits non-zero. Arguments go to bundle, e.g. -o some/folder.
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1

cli=.venv/bin/superset-extensions
[ -x "$cli" ] || cli=$(command -v superset-extensions) || {
  echo "superset-extensions not found: see the README, Option 1, step 1." >&2
  exit 1
}
python=.venv/bin/python
[ -x "$python" ] || python=python3

tmp="${TMPDIR:-/tmp}"
log="${tmp%/}/nlsql-bundle.log"
"$cli" bundle "$@" 2>&1 | tee "$log"
status=${PIPESTATUS[0]}

supx=$(sed -n 's/.*Bundle created: //p' "$log" | tail -1)
if [ "$status" -ne 0 ] || [ -z "$supx" ]; then
  echo >&2
  echo "❌ The bundle failed, so there's no .supx. The output above says why; troubleshoot-build.html has the usual causes." >&2
  exit 1
fi

if ! "$python" - "$supx" <<'EOF'
import sys, zipfile
names = zipfile.ZipFile(sys.argv[1]).namelist()
sys.exit(0 if any("/remoteEntry." in n for n in names) else 1)
EOF
then
  rm -f "$supx"
  echo >&2
  echo "❌ The frontend build failed, so $supx had no panel in it and has been deleted." >&2
  echo "   Run troubleshoot-build.html's check to see why: it runs the frontend build on its own and shows its errors." >&2
  exit 1
fi

echo
echo "✅ $supx has the panel: $("$python" -c 'import sys, zipfile; print(next(n.rsplit("/", 1)[-1] for n in zipfile.ZipFile(sys.argv[1]).namelist() if "/remoteEntry." in n))' "$supx")"
