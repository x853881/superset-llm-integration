#!/usr/bin/env bash
# Starts the eval Superset (docker-compose.eval.yaml) with the plugin as the repo has it now, waits
# until it's ready, and says what llm-eval-suite/.env.eval needs to reach it. Run it again to take
# a newer plugin: it bundles again and restarts Superset, keeping the data.
#   dev/eval-up.sh --load-data DIR    also loads the test tables (llm-eval-suite/test_data/): ACLED,
#                                     WDI_CSV.zip and targets.simple.csv from DIR, and the other
#                                     linked datasets downloaded
set -euo pipefail
cd "$(dirname "$0")/.."

compose=(-f docker-compose.eval.yaml)
data_dir=
if [ "${1:-}" = "--load-data" ]; then
  data_dir=${2:?--load-data needs the folder the ACLED downloads are in}
  data_dir=$(cd "$data_dir" && pwd)
fi

if [ -z "${OPENROUTER_API_KEY:-}" ] && ! grep -qE '^OPENROUTER_API_KEY=.+' .env 2> /dev/null; then
  echo "It needs an OpenRouter key: run dev/up.sh once to be asked for it, or put OPENROUTER_API_KEY=... in .env." >&2
  exit 1
fi

. dev/ports.sh
check_ports "${compose[@]}" -- EVAL_SUPERSET_PORT:8091

echo "Starting. The first time takes about 10 minutes (building images, installing the plugin's packages)."
docker compose "${compose[@]}" up -d --build --wait postgres
docker compose "${compose[@]}" --profile bundle run --rm --build bundler
docker compose "${compose[@]}" up -d --build --wait --force-recreate --no-deps superset

if [ -n "$data_dir" ]; then
  export SUPERSET_NETWORK=superset-llm-eval_default
  DATABASE_URL=postgresql+psycopg2://warehouse:warehouse@postgres:5432/warehouse ACLED_DIR=$data_dir \
    llm-eval-suite/test_data/load_acled.sh || echo "Couldn't load ACLED from $data_dir: see above." >&2
  # The loader stops at the first file it can't find, so leave out the ones that aren't there.
  linked=geo,ourairports,openflights,ucdp
  [ -f "$data_dir/WDI_CSV.zip" ] && linked+=,wdi
  [ -f "$data_dir/targets.simple.csv" ] && linked+=,opensanctions_public
  llm-eval-suite/test_data/download_linked.sh
  DATABASE_URL=postgresql://warehouse:warehouse@postgres:5432/warehouse LINKED_ONLY=$linked \
    LINKED_DOWNLOADS=$data_dir llm-eval-suite/test_data/load_linked.sh
fi

sql() { docker compose "${compose[@]}" exec -T postgres psql -U superset -d "$1" -tAc "$2"; }
database_id=$(sql superset "SELECT id FROM dbs WHERE database_name = 'Warehouse'")
port=${EVAL_SUPERSET_PORT:-$(sed -n 's/^EVAL_SUPERSET_PORT=//p' .env)}
port=${port:-8091}
workers=${EVAL_WORKERS:-$(sed -n 's/^EVAL_WORKERS=//p' .env)}
threads=${EVAL_THREADS:-$(sed -n 's/^EVAL_THREADS=//p' .env)}

echo
echo "The eval Superset is ready at http://localhost:$port (sign in as admin / admin)."
echo "Test tables in the Warehouse:"
for schema in acled geo ourairports openflights ucdp wdi opensanctions_public airports; do
  tables=$(sql warehouse "SELECT count(*) FROM information_schema.tables WHERE table_schema = '$schema'")
  if [ "$tables" != 0 ]; then
    echo "  $schema: loaded"
    continue
  fi
  case $schema in
    acled) how="put the ACLED downloads (listed in llm-eval-suite/test_data/load_acled.py) in a folder and run dev/eval-up.sh --load-data <folder>" ;;
    wdi) how="put WDI_CSV.zip in the folder you give --load-data (see llm-eval-suite/test_data/README.md)" ;;
    opensanctions_public) how="put targets.simple.csv in the folder you give --load-data (see llm-eval-suite/test_data/README.md)" ;;
    airports) how="it's exported from Foundry by hand (see llm-eval-suite/test_data/README.md)" ;;
    *) how="dev/eval-up.sh --load-data <folder> downloads it" ;;
  esac
  echo "  $schema: not loaded; $how"
done
echo
echo "In llm-eval-suite/.env.eval:"
echo "  SUPERSET_URL=http://host.docker.internal:$port"
echo "  SUPERSET_DATABASE_ID=$database_id"
echo "  SUPERSET_SCHEMA=acled"
echo "  SUPERSET_MAX_CONCURRENT=$(( ${workers:-4} * ${threads:-10} ))   (at most; OpenRouter's rate limits may want less)"
echo "  for --local runs, timing through psql: EXAMPLES_DB_CONTAINER=superset-llm-eval-postgres-1"
echo "    EXAMPLES_DB_USER=warehouse EXAMPLES_DB_NAME=warehouse"
echo
echo "Logs: docker compose ${compose[*]} logs -f superset    Stop: docker compose ${compose[*]} stop"
