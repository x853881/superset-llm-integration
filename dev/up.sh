#!/usr/bin/env bash
# Starts the development Superset (docker-compose.yaml) and waits until it's ready. The first time,
# it makes .env from .env.example and asks for the OpenRouter key. Run it again after changing .env.
#   dev/up.sh --fresh    makes .env again from .env.example, keeping the old one as .env.bak and,
#                        if you press Enter at the prompt, your key
# Other arguments go to `docker compose up`, and --profile to compose, e.g. dev/up.sh --profile phoenix
set -euo pipefail
cd "$(dirname "$0")/.."

# Writes $1 to $2 with OPENROUTER_API_KEY set to $KEY, in place of its first (perhaps commented) line.
with_key() {
  awk '
    !done && /^#? *OPENROUTER_API_KEY=/ { print "OPENROUTER_API_KEY=" ENVIRON["KEY"]; done = 1; next }
    { print }
    END { if (!done) print "OPENROUTER_API_KEY=" ENVIRON["KEY"] }
  ' "$1" > "$2"
  chmod 600 "$2"
}

# Asks for the key, or Enter for $1 when there is one. Prints the key; fails when there's none.
ask_key() {
  local key= prompt="OpenRouter API key (from https://openrouter.ai/keys)"
  if [ -t 0 ]; then
    [ -n "$1" ] && prompt="$prompt, or Enter to keep your current one"
    read -rsp "$prompt: " key < /dev/tty || true
    echo > /dev/tty
  fi
  key=${key:-$1}
  if [ -z "$key" ]; then
    echo "It needs an OpenRouter key: run this in a terminal to be asked for it, or put OPENROUTER_API_KEY=... in .env." >&2
    return 1
  fi
  printf '%s' "$key"
}

# The new .env is only put in place once it has a key, so stopping at the prompt changes nothing.
if [ "${1:-}" = "--fresh" ]; then
  shift
  old_key=
  [ -f .env ] && old_key=$(sed -n 's/^OPENROUTER_API_KEY=//p' .env | tail -1)
  key=$(ask_key "$old_key")
  KEY=$key with_key .env.example .env.new
  [ -f .env ] && mv .env .env.bak && echo "Kept your old .env as .env.bak."
  mv .env.new .env
  echo "Made .env again from .env.example, with your key."
fi

if [ ! -f .env ]; then
  key=$(ask_key "")
  KEY=$key with_key .env.example .env.new
  mv .env.new .env
  echo "Made .env from .env.example, with your key. Git ignores it, so it stays on this machine."
elif ! grep -qE '^OPENROUTER_API_KEY=.+' .env; then
  key=$(ask_key "")
  KEY=$key with_key .env .env.new
  mv .env.new .env
  echo "Saved the key in .env."
fi

# .env is a copy, so a default that changes in .env.example later doesn't reach it. Say which
# settings differ, without showing secret values.
drift=$(awk '
  FNR == NR {
    if (match($0, /^#? *[A-Z_]+=/)) {
      line = $0; sub(/^#? */, "", line); eq = index(line, "=")
      example[substr(line, 1, eq - 1)] = substr(line, eq + 1)
    }
    next
  }
  /^[A-Z_]+=/ {
    eq = index($0, "="); name = substr($0, 1, eq - 1); value = substr($0, eq + 1)
    if (!(name in example) || example[name] == "" || example[name] == value) next
    if (name ~ /KEY|PASSWORD|TOKEN|SECRET/) print "  " name " (not shown)"
    else print "  " name ": yours is " value ", .env.example now shows " example[name]
  }
' .env.example .env)
if [ -n "$drift" ]; then
  echo "Your .env sets these differently from .env.example, which can mean a default has changed since you made it:"
  echo "$drift"
  echo "To take the new ones: dev/up.sh --fresh (it keeps your old .env as .env.bak)."
fi

stale=$(sed -n 's/^\(NLSQL_[A-Z0-9_]*\)=.*/\1/p' .env | tr '\n' ' ')
if [ -n "$stale" ]; then
  echo "Your .env sets ${stale}but the plugin's settings no longer go there, so Superset won't see them."
  echo "Move them to dev/settings/dev.local.env."
fi

# --profile is compose's own option, so it goes before `up`; the rest go after.
profiles=() up_args=()
while [ $# -gt 0 ]; do
  case $1 in
    --profile) profiles+=(--profile "$2"); shift 2 ;;
    --profile=*) profiles+=("$1"); shift ;;
    *) up_args+=("$1"); shift ;;
  esac
done
compose() { docker compose ${profiles[@]+"${profiles[@]}"} "$@"; }

estate=
compose config --services | grep -x estate-oracle > /dev/null && estate=yes

. dev/ports.sh
ports=(SUPERSET_PORT:8088 STAND_IN_PORT:8089)
[ -n "$estate" ] && ports+=(ESTATE_ORACLE_PORT:1522 ESTATE_TRINO_PORT:8092)
check_ports ${profiles[@]+"${profiles[@]}"} -- "${ports[@]}"

# The test estate's images are private: when they aren't here yet, log in with the team's read-only
# token and pull them.
if [ -n "$estate" ]; then
  missing=$(compose config --images | grep '/estate-' | while read -r image; do
    docker image inspect "$image" > /dev/null 2>&1 || echo "$image"
  done)
  if [ -n "$missing" ]; then
    token=${ESTATE_GHCR_TOKEN:-$(sed -n 's/^ESTATE_GHCR_TOKEN=//p' .env | tail -1)}
    user=${ESTATE_GHCR_USER:-$(sed -n 's/^ESTATE_GHCR_USER=//p' .env | tail -1)}
    registry=${ESTATE_REGISTRY:-$(sed -n 's/^ESTATE_REGISTRY=//p' .env | tail -1)}
    if [ -n "$token" ] && ! printf '%s' "$token" |
      docker login "${registry%%/*}" -u "$user" --password-stdin > /dev/null; then
      echo "GitHub didn't accept ESTATE_GHCR_TOKEN from .env: check it with the team." >&2
      exit 1
    fi
    echo "Pulling the test estate's images (several GB, the first time only)."
    if ! compose pull estate-oracle estate-trino; then
      echo "Couldn't pull the test estate. Put ESTATE_GHCR_TOKEN=... in .env (ask the team for it), or take COMPOSE_PROFILES=estate out of .env." >&2
      exit 1
    fi
  fi
fi

echo "Starting. The first time takes 10-15 minutes (building images, loading the example data)."
compose up -d --build --wait ${up_args[@]+"${up_args[@]}"}

port=${SUPERSET_PORT:-$(sed -n 's/^SUPERSET_PORT=//p' .env)}
user=${SUPERSET_USERNAME:-$(sed -n 's/^SUPERSET_USERNAME=//p' .env)}
# Superset registers the estate when it starts, but turning the estate on later doesn't restart it.
[ -n "$estate" ] && compose exec -T superset python /app/dev/register_estate.py > /dev/null 2>&1

echo
echo "Superset is ready at http://localhost:${port:-8088} (sign in as ${user:-admin}; the password is SUPERSET_PASSWORD in .env)."
[ -n "$estate" ] && echo "The test estate is in SQL Lab as Estate Oracle and Estate Trino."
echo "Code changes are rebuilt for you: refresh the browser to see them."
echo "Logs: docker compose logs -f superset watcher    Stop: docker compose stop"
