# check_ports COMPOSE_ARGS... -- NAME:DEFAULT...
# Fails, saying what holds it, when a port a setting names (from the environment, else .env, else
# DEFAULT) is taken by something other than this stack's own containers. A port taken by something
# else stops compose halfway, and can leave a container that never joins the network once it does
# start.
check_ports() {
  local compose=() setting name port holder published process ours
  while [ "$1" != "--" ]; do compose+=("$1"); shift; done
  shift
  ours=$(docker compose ${compose[@]+"${compose[@]}"} ps -q --no-trunc 2> /dev/null || true)
  for setting in "$@"; do
    name=${setting%%:*}
    port=${!name:-$(sed -n "s/^$name=//p" .env 2> /dev/null)}
    port=${port:-${setting#*:}}
    holder=
    published=$(docker ps --no-trunc --filter "publish=$port" --format '{{.ID}} {{.Names}}')
    if [ -n "$published" ]; then
      holder=$(echo "$published" | while read -r id container; do
        grep -qxF "$id" <<< "$ours" || echo "container $container"
      done | head -1)
    elif command -v lsof > /dev/null; then
      process=$(lsof -nP -iTCP:"$port" -sTCP:LISTEN -Fc 2> /dev/null | sed -n 's/^c//p' | head -1 || true)
      holder=${process:+process $process}
    fi
    if [ -n "$holder" ]; then
      echo "Port $port ($name) is in use by $holder. Stop it (another Superset from this repo?), or set $name to a free port in .env." >&2
      return 1
    fi
  done
}
