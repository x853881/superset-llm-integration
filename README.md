# Superset LLM Integration

A Superset extension adding an AI assistant panel to SQL Lab: describe, refine, fix, speed up
("Accelerate") and generate SQL with any OpenAI-compatible LLM, beside Superset's own editor. Every
LLM call is logged with the Superset user who made it, and can be sent to Arize Phoenix.

It also adds two tabs under SQL Lab's editor, beside Results and Query history: **Break it down**
(the query laid out and syntax-coloured, explained section by section beside it) and **Query
Estimator** (the planner's view of the query: impact, rows, cost, warnings and the plan tree - the
query is never run). And the assistant reads the structure of every schema in the tab's database -
tables, columns, keys, indexes, and the planner's estimate of each table's size; never the data - so
questions about that database come with it, narrowed to the tables each user may see. The first
person to open the panel on a database starts that read in the background, and it's checked for
added and dropped tables now and then after. SQL the assistant writes is laid out
the way SQL Lab's own Format SQL would before it reaches the editor.

SQL Lab's selected schema is ignored throughout: queries here qualify every table with its schema.

See [docs/architecture.md](docs/architecture.md) and [docs/ui.md](docs/ui.md). Built with the
[Superset Extensions CLI](https://superset.apache.org/developer-docs/extensions/quick-start/).

The acceptance tests are in [e2e/](e2e/). They are Playwright tests that drive SQL Lab against this
repo's docker compose, with an LLM stand-in that replays recorded model answers, so they need no API
key. See [e2e/README.md](e2e/README.md) for setup, the harness's replay, record and pass-through
modes, and how to write tests.

## Contents

- [Two ways to run it: pick one](#two-ways-to-run-it-pick-one)
- [Option 1: Local development (recommended to start)](#option-1-local-development-recommended-to-start)
- [Option 2: Install into your own Superset](#option-2-install-into-your-own-superset)
- [Troubleshooting](#troubleshooting)
- [Configuration](#configuration)

## Two ways to run it: pick one

| | **Option 1: Local development** | **Option 2: Install into your own Superset** |
|---|---|---|
| Use it when | You want to try the extension or work on its code | You already run Superset and want to add the extension to it |
| Superset comes from | This repo's `docker-compose.yaml` (starts its own Superset) | Your own Superset checkout, e.g. `../superset` |
| API key goes in | `.env` in **this** repo | `docker/.env-local` (or `superset_config_docker.py`) in **your Superset checkout** |
| Code changes | Picked up automatically | Rebuild the `.supx` and restart Superset |

> **Don't run both at once.** They are alternatives, and both use port 8088. Keys and config files
> for one are never read by the other.

### What you need

- [Docker Desktop](https://www.docker.com/products/docker-desktop/), running
- An [OpenRouter API key](https://openrouter.ai/keys) (starts with `sk-or-v1-`)
- Only for the backend tests, or to build a `.supx` (Option 2): Python 3.10 or later. A Mac's own
  `python3` is 3.9, so use Homebrew's (`brew install python@3.11`).

## Option 1: Local development (recommended to start)

**1. Start it**, from the root of this repo:

```sh
dev/up.sh
```

Or in PyCharm, run **Dev Superset** (it's in the run configurations, from `.run/`).

The first time, it makes a `.env` file from `.env.example` and asks for your OpenRouter key. `.env` is
gitignored, so the key is never committed. Then it starts everything in Docker and waits until
Superset is ready. The first start takes 10-15 minutes (building the images, then loading the
example databases); later starts are quick.

Everything runs in Docker, including the watcher that builds the extension (`superset-extensions dev`)
into `dist/` and rebuilds it whenever you change the code. If you used to run that watcher yourself,
stop it: two watchers would both write `dist/`.

**2. Open http://localhost:8088** and log in as `admin` / `admin`. Open **SQL Lab**, and the
assistant panel is beside the editor.

### Day to day

- **Code changes**: the watcher rebuilds them in seconds. Refresh the browser to see them.
- **Changed `.env`?** Run `dev/up.sh` again: it recreates whatever the change affects.
- **Start your settings over**, for example when `dev/up.sh` says a default has changed since you
  made `.env`. It makes `.env` again from `.env.example`, keeps the old one as `.env.bak`, and keeps
  your key if you press Enter:

  ```sh
  dev/up.sh --fresh
  ```
- **See the logs**: `docker compose logs -f superset watcher`
- **Stop**: `docker compose stop`; `dev/up.sh` (or `docker compose up -d`) starts it again.
- **Start over with a clean database**: `docker compose down -v` (deletes the example data, which is
  reloaded on the next start)
- **Run the backend tests** (one time: `python3.11 -m venv .venv` and
  `.venv/bin/pip install -e 'backend[dev]'`): `cd backend && ../.venv/bin/python -m pytest`

### The plugin's settings in dev

Dev runs with the settings we recommend everywhere, [deploy/recommended.env](deploy/recommended.env),
plus the few that [dev/settings/dev.env](dev/settings/dev.env) changes for development. To try a
setting of your own, put it in `dev/settings/dev.local.env` (git ignores it), as `NAME=value`, and
run `dev/up.sh` again. The settings are listed in [Configuration](#configuration).

The acceptance tests use [dev/settings/e2e.env](dev/settings/e2e.env) instead of `dev.env`, and the
evals' Superset [dev/settings/eval.env](dev/settings/eval.env).

### Optional: trace every LLM call in Arize Phoenix

Add this line to `dev/settings/dev.local.env`:

```sh
NLSQL_PHOENIX_ENDPOINT=http://phoenix:6006
```

Then start with `dev/up.sh --profile phoenix`. Phoenix is at http://localhost:6006.

### Optional: the test estate (Oracle and Trino)

The test estate is waxwing-sql's test databases: an Oracle and a Trino full of schemas, near copies,
a data dictionary and deliberate mess, like a customer's. It comes as two private images. Add these
lines to `.env` (ask the team for the token: it's read-only, and like the OpenRouter key it stays in
`.env`):

```sh
COMPOSE_PROFILES=estate
ESTATE_REGISTRY=ghcr.io/...
ESTATE_GHCR_USER=...
ESTATE_GHCR_TOKEN=...
```

Then run `dev/up.sh`. The first time, it pulls the images (several GB), and Oracle imports the estate
(about 90 seconds). Superset then has two more databases, **Estate Oracle** and **Estate Trino**,
both read-only. Docker needs about 10 GB of memory for them.

Leave `NLSQL_SEMANTIC_SCHEMA_ENABLED` on and the examples' semantic schema goes to every database,
the estate's too: add `NLSQL_SEMANTIC_SCHEMA_ENABLED=false` to `dev/settings/dev.local.env` to see what
the plugin makes of the estate on its own.

From the host, Oracle is on port 1522 and Trino on 8092 (`ESTATE_ORACLE_PORT`, `ESTATE_TRINO_PORT`).
A newer estate is a new `ESTATE_TAG`; it starts on a fresh Oracle volume.

### The evals' own Superset

The LLM-quality suite ([llm-eval-suite/](llm-eval-suite/)) wants a Superset that answers several
requests at once and holds its test tables. `dev/eval-up.sh` starts one beside the development
Superset, at http://localhost:8091:

```sh
dev/eval-up.sh --load-data ~/Downloads
```

`--load-data` is only needed the first time. It takes the folder holding the files you download by
hand: ACLED's (listed in [load_acled.py](llm-eval-suite/test_data/load_acled.py), and an ACLED
account is needed), and, if you want those datasets, `WDI_CSV.zip` and `targets.simple.csv` (see
[test_data/README.md](llm-eval-suite/test_data/README.md#linked-open-datasets)). It downloads the
other linked datasets itself, about 75 MB. When it's ready, it lists which test tables are loaded
and what any missing ones need. The tables stay until you run
`docker compose -f docker-compose.eval.yaml down -v`.

It differs from the development Superset in these ways:
- It runs gunicorn, 4 workers of 10 threads (`EVAL_WORKERS`, `EVAL_THREADS` in `.env`).
- It has the plugin as the repo had it when it started, so edits made during a run don't change
  that run. Run `dev/eval-up.sh` again to take your latest code.
- The plugin calls OpenRouter itself, with the key in `.env`, and with the settings we recommend
  ([deploy/recommended.env](deploy/recommended.env)), changed only as
  [dev/settings/eval.env](dev/settings/eval.env) says. To try a setting in a run, put it in
  `dev/settings/eval.local.env` and run `dev/eval-up.sh` again.
- SQL Lab can't change the Warehouse database, as the suite runs the SQL it gets back.

When it's ready, it prints the lines `llm-eval-suite/.env.eval` needs to reach it.

## Option 2: Install into your own Superset

Use this to add the extension to an existing Superset deployment. Every command after step 1
runs in **your Superset checkout**, not in this repo.

**1. Build the extension** in this repo, with the extensions CLI (one time: `python3.11 -m venv .venv`
and `.venv/bin/pip install apache-superset-extensions-cli`):

```sh
scripts/bundle.sh
```

This creates `nltosqlandback-0.1.0.supx`. It runs `.venv/bin/superset-extensions bundle`, then checks the
`.supx` has the panel in it: when the frontend build fails, `bundle` carries on and writes a `.supx` without
it. If the script says so, [troubleshoot-build.html](troubleshoot-build.html) helps find out why.

**2. Get Superset running** (skip this if you already have it). In a folder next to this repo:

```sh
git clone https://github.com/apache/superset.git
cd superset
git checkout 6.1.0
docker compose up
```

Check that it starts and you can log in, then stop it with `docker compose down`.

**3. Install the extension.** Copy `nltosqlandback-0.1.0.supx` into the Superset checkout's
`docker/extensions-installed/` folder.

**4. Add the extension's config.** Copy [deploy/superset_config_docker.py](deploy/superset_config_docker.py)
from this repo to `docker/pythonpath_dev/superset_config_docker.py` in the Superset checkout.
Superset's own `docker/pythonpath_dev/superset_config.py` loads it automatically.

**5. Add the recommended settings and your API key** to `docker/.env-local` in the Superset
checkout (make it if it isn't there; Superset's compose file reads it if it exists):

- Copy in the lines of [deploy/recommended.env](deploy/recommended.env): the model and the other
  settings we recommend.
  If the Superset already has settings of its own, open [deploy/settings.html](deploy/settings.html)
  in a browser instead: drop `recommended.env` and your current settings on it, decide where they
  differ, and it gives you the merged settings and a note for us on what you kept and why.
- Add `OPENROUTER_API_KEY=sk-or-v1-...`, so the key stays out of the config file. Or put the key
  straight into `superset_config_docker.py`.

Every other setting is optional (see [Configuration](#configuration)). Set one in
`docker/.env-local` too, or in `superset_config_docker.py`, which names them all, commented out.

**6. Start Superset again**, still in the Superset checkout:

```sh
docker compose up
```

To update the extension later, repeat steps 1, 3 and 6. Replacing the `.supx` isn't enough on its
own: Superset only loads the extension's backend when it starts.

### An endpoint that wants a client certificate

If the model endpoint on site wants mutual TLS, the certificate and key go in as files, never in
the `.supx` or the config file. With Superset's compose setup, put them in `docker/certs/` in the
Superset checkout: the compose file already mounts `docker/` at `/app/docker`. Make them readable
only by you (`chmod 600`), and point the config at them:

    NLSQL_LLM_CLIENT_CERT = "/app/docker/certs/client.pem"
    NLSQL_LLM_CLIENT_KEY = "/app/docker/certs/client.key"
    NLSQL_LLM_CA_BUNDLE = "/app/docker/certs/ca.pem"    # if its certificate is from an in-house CA

On Kubernetes, mount a Secret as files the same way. A certificate that comes as a `.p12` or
`.pfx` needs converting to PEM first:

    openssl pkcs12 -in client.p12 -clcerts -nokeys -out client.pem
    openssl pkcs12 -in client.p12 -nocerts -out client.key

An encrypted key needs `NLSQL_LLM_CLIENT_KEY_PASSWORD`, best set in `docker/.env-local` rather than
in a file. The embedding calls use the same certificate unless they're given their own (see below).

## Troubleshooting

**`401 Client Error: Unauthorized for url: https://openrouter.ai/api/v1/...`** in the logs.
Superset didn't get a valid API key.

- Option 1: check `.env` exists in this repo's root and contains `OPENROUTER_API_KEY=...`, then run
  `dev/up.sh`. A plain restart keeps the old (empty) value.
- Option 2: check the key is in your Superset checkout's `docker/.env-local` or
  `superset_config_docker.py`. Putting it in this repo does nothing for Option 2, and vice versa.
- Still failing? The key may be revoked or out of credit. Check it at https://openrouter.ai/keys.

**`zsh: command not found: superset-extensions`.** For Option 2's bundle: the CLI is in the repo's
virtualenv. Run `.venv/bin/superset-extensions`, or `source .venv/bin/activate` first.

**`port is already allocated` / port 8088 in use.** Another Superset is running, probably the
other option. Stop it with `docker compose down` in its folder.

**The panel doesn't appear in SQL Lab.** Work down from the server to the browser:

1. **Did Superset load the extension?** Its log says `Loaded extension 'waxwing.nltosqlandback'`
   at start-up, and `/api/v1/extensions/` in the browser lists it. If not: `ENABLE_EXTENSIONS` is
   off (the config wasn't read), the `.supx` isn't in `EXTENSIONS_PATH`, or Superset wasn't
   restarted after it was copied.
2. **Did the backend read our settings?** The log says `AI Assistant backend loaded:` followed by
   the model, embeddings, database info, structure read and dictionary in effect (never the key) and the settings
   that came from the environment. Defaults where you set something mean neither was read: with Superset's docker
   compose, a failing import of `superset_config_docker.py` falls back to the defaults silently.
3. **Did the panel's code load, and which build?** The browser console on SQL Lab says
   `[AI Assistant] loaded, build <commit>, built <time>`. No line means the browser never got the
   bundle (try a hard refresh); a different commit means an old `.supx`. If the console instead says
   `Error setting up extensions`, with a 403 on `/api/v1/extensions/`, Superset stopped you before
   any extension loaded: none of your roles has **can get list** and **can content** on
   **ExtensionsRestApi**. Gamma, Alpha and Admin have them; `sql_lab` on its own doesn't. Add them
   in Settings → List Roles → edit the role → Permissions.
4. **Is the panel hidden from you?** The next console line says `panel shown: ...` or
   `panel hidden: ...`, naming your roles. The panel needs a role with a permission on
   `nltosqlandback`. Give one, or build with `NLSQL_IGNORE_ROLES=true` to show it to everyone.
   `window.nltosqlandback` in the console holds the build and the answer.
5. **Is SQL Lab's right sidebar collapsed?** The panel lives there.

**My code changes don't show up.** Check the watcher is running and its last build worked
(`docker compose logs watcher`), then refresh the browser.

**The panel shows nothing until the answer is complete.** See [Streaming](#streaming): a reverse
proxy may be buffering the response.

## Configuration

All settings are optional; the ones we recommend are in [deploy/recommended.env](deploy/recommended.env),
each with its reason. Set each one either as an environment variable of the same name, or in
your Superset config: `dev/superset_config.py` for Option 1, or
`docker/pythonpath_dev/superset_config_docker.py` in your Superset checkout for Option 2. The
environment comes first, so a deployment can change a setting with a restart rather than a new config
file. An environment variable is read as the setting's type: `true` or `false` (also `yes`/`no`,
`on`/`off`, `1`/`0`), a number, a list as JSON or comma-separated (`HR,FINANCE`), a dict as JSON.
`NLSQL_STRUCTURE_READ` is text or a dict: JSON when it starts with `{`, otherwise text. An
empty one counts as unset, except for text settings, and it can't say `None`.

At start-up the log names the settings that came from the environment and any config ones they
override, and warns about `NLSQL_` names it doesn't know, which are usually typos, and about settings
set both ways to different values.

> `deploy/recommended.env` points the chat and embedding models at OpenRouter
> (`google/gemma-4-31b-it` and `qwen/qwen3-embedding-8b`), and Option 1 also turns on the semantic
> schema, for the examples database. The defaults below apply when a setting isn't set at all.

| Setting | Default | What it does |
|---|---|---|
| `NLSQL_LLM_BASE_URL` / `NLSQL_LLM_MODEL` / `NLSQL_LLM_API_KEY` | local Ollama, `gemma3:4b` | The OpenAI-compatible chat model. |
| `NLSQL_EMBEDDING_BASE_URL` / `NLSQL_EMBEDDING_API_KEY` | local Ollama | The OpenAI-compatible embeddings endpoint - used with `NLSQL_SEMANTIC_SCHEMA_ENABLED`, and with `NLSQL_SCHEMA_EMBEDDINGS`. |
| `NLSQL_EMBEDDING` | `nomic-embed-text`, with its `search_document: ` and `search_query: ` prefixes | How tables (the document side) and requests (the query side) are embedded. Either one model for both, `{"model": "qwen/qwen3-embedding-8b", "query": {"prefix": "Instruct: ...\nQuery:"}}`, or a different model for each, such as a model's two aliases: `{"document": {"model": "embed-v4-search-document"}, "query": {"model": "embed-v4-search-query"}}`. Never both, and never the same model for both sides. Each side may have a `"prefix"`, put before its text, and an `"extra"`, fields added to each request's body. A prefix is only for a model trained to read one: nomic's `search_document: ` / `search_query: ` are nomic's alone, and Cohere reads none. Cohere through one endpoint is told the side by `input_type` instead: `{"model": "cohere-embed-v4-text", "document": {"extra": {"input_type": "search_document"}}, "query": {"extra": {"input_type": "search_query"}}}`. The two sides must give vectors from the same model. Interrogate again after changing the document side (its model, prefix or extra): table vectors made another way aren't used. Replaces `NLSQL_EMBEDDING_MODEL`, `NLSQL_EMBEDDING_DOCUMENT_PREFIX` and `NLSQL_EMBEDDING_QUERY_PREFIX`: any of those still set stops embeddings, with a message saying so. |
| `NLSQL_LLM_TIMEOUT_SECONDS` | `600` | How long to wait for a completion. |
| `NLSQL_LLM_REQUEST_USAGE` | `True` | Ask for token usage on streamed calls (`stream_options.include_usage`) - what puts token counts in the log. Turn off for a server that rejects it. |
| `NLSQL_LLM_THINKING` | none | Turn the model's thinking on (`True`) or off (`False`) for every chat call: sent as OpenRouter's `reasoning` object to OpenRouter, and as `chat_template_kwargs.enable_thinking` (vLLM, SGLang) to any other endpoint. Unset, neither is sent, so the endpoint's own default applies. |
| `NLSQL_LLM_TEMPERATURE` / `NLSQL_LLM_TOP_P` / `NLSQL_LLM_TOP_K` | `0.8` (`1.0` with thinking on) / `0.95` / `64`, on OpenRouter only | Sampling sent with every chat call: temperature (0 to 2), nucleus sampling (above 0, at most 1) and top-k sampling (a whole number above 0). Unset, calls to OpenRouter get the production model server's defaults, so its providers all sample the same way, and calls to any other endpoint get none, so that server's own defaults apply. Set, they're sent to any endpoint; `None` sends none. |
| `NLSQL_LLM_PROVIDER_ROUTING` | bf16 (production's precision), on OpenRouter only | OpenRouter's [`provider` routing object](https://openrouter.ai/docs/features/provider-routing), sent with every chat call. Unset, calls to OpenRouter get `{"quantizations": ["bf16"]}` - every call on endpoints serving the model at bf16, and a call that fails retried on another bf16 endpoint, never one at another precision - and calls to any other endpoint get none. Set, it's sent to any endpoint; `None` or `{}` sends none. |
| `NLSQL_LLM_RATE_LIMIT_RETRIES` | `4` | How many times a chat call the endpoint rate-limits (HTTP 429) is tried again before it fails, waiting 2, 4, 8 then 16 seconds, or as long as the endpoint's `Retry-After` asks, up to 30. Only before any of the answer has arrived. `0` turns it off. |
| `NLSQL_LLM_USER_HEADER` | off | Send the Superset username with every LLM and embedding call, as this HTTP header (e.g. `"X-Superset-User-Name"`) - for a gateway that tracks usage or sets limits per user. The value is percent-encoded UTF-8 (`José` → `Jos%C3%A9`; plain ASCII is sent as it is), so decode it with `unquote`. Not sent for a call that isn't for a user. A username is personal data: think twice before sending it to a hosted provider. |
| `NLSQL_LLM_CLIENT_CERT` / `NLSQL_LLM_CLIENT_KEY` | none | A client certificate for an HTTPS endpoint that wants one (mutual TLS): paths to PEM files the Superset process can read. The certificate file may hold its key, in which case leave `_CLIENT_KEY` unset. Read again whenever a file changes, so a certificate rotated in place needs no restart. |
| `NLSQL_LLM_CLIENT_KEY_PASSWORD` | none | The key's password, if it's encrypted. Best as an environment variable, so it isn't in a file. |
| `NLSQL_LLM_CA_BUNDLE` | the system's | The CAs (a PEM file) to trust for the endpoint's own certificate, in place of the system's - for an endpoint with a certificate from an in-house CA. |
| `NLSQL_EMBEDDING_CLIENT_CERT` / `NLSQL_EMBEDDING_CLIENT_KEY` / `NLSQL_EMBEDDING_CLIENT_KEY_PASSWORD` / `NLSQL_EMBEDDING_CA_BUNDLE` | the `NLSQL_LLM_*` ones | The same for the embedding endpoint. |
| `NLSQL_SEMANTIC_SCHEMA_ENABLED` | `False` | Give prompts a schema section from the bundled semantic schema (embedding search), which describes Superset's example datasets. It only applies when the tab's database is Superset's examples database; other databases use what **Interrogate DB** found, as when it's off. Needs the `NLSQL_EMBEDDING` settings. |
| `NLSQL_DB_INFO` | `True` | Run with database information: read each database's structure and data dictionary, and put them in prompts. Off, neither is read, Interrogate DB is refused, prompts get no database section (nor the bundled semantic schema), and `db-knowledge` answers `{"status": "off"}`, so the panel hides Ask and the knowledge bar. Accelerate and Fix still read the query's plan. |
| `NLSQL_INTERROGATE_MAX_TABLES` | `3000` | The most tables (and views), across all schemas, one Interrogate DB reads. |
| `NLSQL_INTERROGATE_ON_FIRST_USE` | `True` | Start reading a database in the background when someone first opens the panel on it and nothing is known about it - every schema its connection can see. Off, someone has to press "Read the database". |
| `NLSQL_INTERROGATE_CHECK_SECONDS` | `3600` | How old the last check of a database gets before opening the panel starts another: list each schema's tables, read the added ones, drop the gone ones. `0` never checks. |
| `NLSQL_INTERROGATE_LOCK_SECONDS` | `1800` | How long the lock that keeps reads of a database one at a time lasts. It isn't renewed, so it must outlast the longest read; a process that dies holding it blocks reads of that database until it runs out. |
| `NLSQL_SYSTEM_USER` | off | The Superset user that reads every database on a schedule, so what's known is ready before anyone opens the panel. While it's set, opening the panel starts no reads. It reads structure only, as that user, and prompts still show each user only their own tables. See `system_reads.py`. |
| `NLSQL_SYSTEM_READ_SCHEDULE` | `3600` | Seconds between those rounds, after one a minute after start-up; `0` for start-up only. Each round fills databases nothing is known about and checks the rest; one process runs it. |
| `NLSQL_STRUCTURE_READ` | `"per_table"` | How Interrogate DB reads the structure: `"per_table"` (about five inspector calls per table), `"per_schema"` (about six catalog queries per schema) or `"per_database"` (about six catalog queries for all the schemas). Catalog queries exist for Oracle and Trino; other engines are read per table. A dict sets it per Superset database name, with `"default"` for the rest. |
| `NLSQL_STRUCTURE_TIMEOUT_SECONDS` | `120` | The timeout for each of those catalog queries. |
| `NLSQL_INTERROGATE_ROW_ESTIMATES` | `True` | Have the planner estimate each table's row count while interrogating (one `EXPLAIN` per 60 tables, never run; each shows in the user's query history). |
| `NLSQL_INTERROGATE_DESCRIPTIONS` | `False` | Also have the model describe each table and its less obvious columns (one call per ~25 tables) and read table comments. Off, the structure alone is kept - far fewer calls and a much smaller prompt. |
| `NLSQL_INTERROGATE_SEARCH_WORDS` | `False` | Also have the model write, for each table, up to 12 words a person might use for what's in it that its names don't say ("rail" for `travel.trips`). They're only used to match requests to tables by words when there are no embeddings, and never go in a prompt. With descriptions on, the describe calls write them; without, a lighter pass does, from the names alone (one call per ~60 tables). Read the database again after turning it on. |
| `NLSQL_INTERROGATE_EXCLUDE_SCHEMAS` | the database's own (`information_schema`, `pg_catalog`, Oracle's `SYS`, `SYSTEM`…) | Schemas never interrogated - a list that replaces the default one. |
| `NLSQL_INTERROGATE_SCHEMAS` | all | Only these schemas, if set. |
| `NLSQL_SCHEMA_SOURCE` | `inspector,catalog,dictionary,datasets` | Where Interrogate DB gets its list of schemas and tables, tried in order until one finds a schema to read: `inspector` (Superset's own listing, as SQL Lab's), `catalog` (the system views: Oracle's `all_tables` and `all_views`, Trino's `information_schema`), `dictionary` (what the data dictionary describes), `datasets` (the tables Superset has as datasets) or `named` (the schemas `NLSQL_INTERROGATE_SCHEMAS` names, without listing). A source that gives schemas but not their tables leaves the tables to Superset's listing. When none finds a schema, the read's message says what every source found. |
| `NLSQL_DATA_DICTIONARY` | none | Where the site describes its schemas, tables and columns: a dict with an optional `"schemas"`, `"tables"` and `"columns"` level, each `{"table": ..., "columns": {...}}` naming its table and that table's `schema`, `table`, `column` and `description` columns as the level needs them, plus `"database"` (the Superset database it's in; default the one being read) and `"max_rows"`. Interrogate DB reads each table with one fixed `SELECT`, its descriptions go into prompts, and the dictionary's tables are left out of what's kept. The result says how much it describes and how many entries matched nothing. See `data_dictionary.py`. |
| `NLSQL_DATA_DICTIONARY_TABLE` | none | The older single-table form, used when `NLSQL_DATA_DICTIONARY` isn't set: one table in the database describing all three levels (e.g. `"metadata.data_dictionary"`). |
| `NLSQL_DATA_DICTIONARY_COLUMNS` | `schema_name`, `table_name`, `column_name`, `description` | That table's columns, as a dict with keys `schema`, `table`, `column` and `description`. A row with no column describes its table; one with no table either describes its schema. |
| `NLSQL_DATA_DICTIONARY_MAX_ROWS` | `200000` | The most rows of it read. |
| `NLSQL_DERIVED_COLUMN_SUFFIXES` | `_CLEANSED`, `_TRANSLITERATED`, `_TRANSLATED` | Column name suffixes that mark a converted copy of another column, as a dict of suffix to `"cleansed"`, `"transliterated"` or `"translated"`. Prompts say which is which and how to choose. |
| `NLSQL_HIDE_CLEANSED_ORIGINALS` | `True` | Leave a cleansed column's original out of prompts (unless it's a key), so the model can't pick the wrong one. |
| `NLSQL_RAW_SCHEMA_SUFFIX` | `_RAW` | A schema ending in this (any case) is the raw copy of the one without it, which users are meant to use: Interrogate DB doesn't read it when that schema is read too, so its tables are never offered to the model or embedded. A raw schema with no partner, or one `NLSQL_INTERROGATE_SCHEMAS` names, is read as usual. Set it blank to read every schema. |
| `NLSQL_SCHEMA_MAX_CHARS` | `120000` | How much interrogated structure a prompt gets. Past this, with `NLSQL_SCHEMA_EMBEDDINGS` on, the tables closest to the request come first, described, until it's full. Without, column types and indexes go, then the tables that match the request's words worst are left out. |
| `NLSQL_SCHEMA_EMBEDDINGS` | `False` | Have Interrogate DB embed every table (its names and descriptions, with `NLSQL_EMBEDDING`'s document side, one call per 32 tables), so a database too big for one prompt gets the tables closest to each request, and the tables they join to. The vectors are kept once for the whole Superset, by a hash of the document model, its prefix and the table text, so only tables not embedded before, in any database, are embedded. Interrogate again after turning it on or changing the document model. |
| `NLSQL_TABLE_SELECTION` | `"embedding"` | How the tables for the SQL prompt are picked when they don't all fit: `"embedding"` (the closest, until the prompt is full), `"embedding-reasoning"` (the same, the SQL call with reasoning), `"embedding-then-model"` (the closest `NLSQL_TABLE_SELECTION_SHORTLIST` go to a model call that picks the ones the request needs, and how they join), `"embedding-then-model-reasoning"`, or `"embedding-then-model-tools"` (the picking call may first look up more tables, `NLSQL_TABLE_SELECTION_LOOKS` times). Without embeddings "closest" means the best match by words: BM25 over each table's names, columns, descriptions, search words (`NLSQL_INTERROGATE_SEARCH_WORDS`) and its schema's description. A picking call that fails falls back to the first. See `table_selection.py`. |
| `NLSQL_TABLE_SELECTION_ALLOWED` | the default only | The options a user may choose in the panel, for comparing them on site. |
| `NLSQL_TABLE_SELECTION_ROLES` | `["Admin"]` | The roles that may choose; everyone else gets the default. |
| `NLSQL_TABLE_SELECTION_SHORTLIST` / `NLSQL_TABLE_SELECTION_MAX` / `NLSQL_TABLE_SELECTION_LOOKS` / `NLSQL_TABLE_SELECTION_MAX_CHARS` | `40` / `12` / `3` / `60000` | How many tables the picking call is offered, the most it may pick, how many times it may look further, and how much of its prompt they take before their columns are left out. |
| `NLSQL_TABLE_SELECTION_TOP_N` | none | The most of the closest tables the SQL prompt lists, even when more would fit. |
| `NLSQL_LLM_REASONING_ON` / `NLSQL_LLM_REASONING_OFF` | none | What to add to the SQL call's request body to turn the model's reasoning on or off, for the options with and without it - it depends on the model service (OpenRouter: `{"reasoning": {"enabled": True}}`). Nothing is sent unless set. |
| `NLSQL_FORMAT_GENERATED_SQL` | `True` | Lay generated SQL out one clause per line (Superset's own formatter, i.e. sqlglot) before it reaches the editor. |
| `NLSQL_MARK_TERMS` | `True` | Have the model mark terms a SQL user may not know ("hash join", "O(n log n)") in its explanations; the panel highlights them and shows their meaning on hover. |
| `NLSQL_BREAKDOWN_LARGE_TABLE_ROWS` | `1000000` | Break it down hints at a join or filter on a table at least this big (planner estimate) on a column no index starts with. |
| `NLSQL_SCHEMA_TOP_K` | `8` | How many tables of semantic schema a prompt gets. |
| `NLSQL_VALIDATE_WITH_EXPLAIN` | `True` | Have the database plan (`EXPLAIN`, never run) every query the model writes, as a validity check. |
| `NLSQL_EXPLAIN_TIMEOUT_SECONDS` | `30` | Timeout passed to Superset's `Database.execute` for a plan. |
| `NLSQL_LLM_LOG_ENABLED` | `True` | One `llm_call {json}` line per model call on the `waxwing.nltosqlandback.llm_calls` logger (plus `nlsql_request` and `tool_call` lines). |
| `NLSQL_LLM_LOG_PROMPTS` | `False` | Include prompt and response text in those lines. |
| `NLSQL_LLM_LOG_FILE` | none | Also append them, as JSONL, to this file. |
| `NLSQL_PHOENIX_ENDPOINT` | none | Arize Phoenix (or any OTLP/HTTP collector) base URL, e.g. `http://phoenix:6006`; spans go to `<this>/v1/traces`. |
| `NLSQL_PHOENIX_PROJECT` | `superset-sql-assistant` | The Phoenix project the spans land in. |
| `NLSQL_PHOENIX_API_KEY` / `NLSQL_PHOENIX_HEADERS` | none | Auth for the collector (`Authorization: Bearer …`) / any other headers. |
| `NLSQL_PHOENIX_INCLUDE_PROMPTS` | `True` | Prompt and response text on the spans. |
| `SQL_VALIDATORS_BY_ENGINE` | Superset's | Superset's own setting; when it names a validator for the engine, generated SQL must pass it too. |

Every log line and span carries the Superset user's id and username (`user.id`, `user.name`), read
from the session, along with the request id, database, schema and dialect. A log line looks like:

    llm_call {"callId": "114774af535e9d3a", "endpoint": "accelerate", "user.id": 1, "user.name": "admin",
      "requestId": "live-1", "databaseId": 1, "dialect": "postgres", "traceId": "ccf3…", "purpose": "accelerate",
      "attempt": 1, "gen_ai.system": "openrouter", "gen_ai.request.model": "google/gemma-4-31b-it",
      "gen_ai.usage.input_tokens": 627, "gen_ai.usage.output_tokens": 249, "totalTokens": 876,
      "costUsd": 0.00014736, "timeToFirstTokenMs": 1114, "durationMs": 12982, "outcome": "ok", ...}

The extension never runs SQL for data. The only thing it asks a database to do is plan a query
(`EXPLAIN`), through Superset's own `Database.execute` and permission checks - see
[docs/architecture.md](docs/architecture.md).

## Running with hot reload

[Option 1](#option-1-local-development-recommended-to-start) is the hot-reload setup: `dev/up.sh`.

Superset never calls OpenRouter itself: it talks to the LLM stand-in (`e2e/stand-in/`), which by
default passes every request through to OpenRouter with your key. The acceptance tests switch the
same stand-in to replaying recordings.

Acceptance tests (Playwright, against this repo's docker compose, with the LLM stand-in replaying
recordings) live in [e2e/](e2e/); see [e2e/README.md](e2e/README.md). They test the plugin as the
watcher service has built it:

    cd e2e && npm install && npx playwright install chromium
    npm run harness:replay && npm test

## Explaining SQL errors

The panel offers to explain - and correct - the errors the editor is showing against a query. It
takes them from two places:

- **Failed runs.** Whatever the database said when the query last ran. Always available.
- **Superset's SQL validator.** The same `validate_sql` call that draws the error markers in the
  editor's gutter, which only answers when the deployment has a validator configured for that
  database's engine. That is off by default; to turn it on, set `SQL_VALIDATORS_BY_ENGINE` in your
  Superset config, e.g.

        SQL_VALIDATORS_BY_ENGINE = {"postgresql": "PostgreSQLValidator", "presto": "PrestoDBSQLValidator"}

  Without it the panel simply never has gutter errors to talk about, and falls back to failed runs.

## Streaming

Every LLM-backed endpoint answers with a server-sent event stream: the steps the call plans to take,
each one's outcome and duration as it happens, the model's own reasoning as it thinks (for a model
that reports any), and the answer as it is written. Nothing needs configuring for this, but two
things can hide it:

- **The extension has to be reloaded.** The backend is loaded when Superset starts, so replacing the
  `.supx` is not enough - restart Superset. To check which one is running, look at the request your
  LLM server logs: the current build sends `"stream": true`.
- **A reverse proxy must not buffer the response**, or the panel shows nothing until each call
  finishes. The responses set `X-Accel-Buffering: no` and `Cache-Control: no-cache, no-transform`,
  which is enough for nginx's defaults.

## What takes the time, on a local model

A call against a local model is mostly two waits, and the panel names both as they happen:

- **Reading the prompt.** The schema section dominates it - a request sent with 8 tables of schema
  runs to ~9,000 tokens, which a 12B model on a laptop takes over a minute just to read, before it
  writes anything. `NLSQL_SCHEMA_TOP_K` (default 8) is the lever: fewer tables means a much shorter
  prompt, at the cost of the model not seeing a table it might have needed.
- **Thinking.** A reasoning model can spend minutes here. Its thinking is streamed into the panel as
  it writes it, so the wait is at least legible, but a non-reasoning model of the same size will
  answer far sooner.
