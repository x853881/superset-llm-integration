# Superset config for the nltosqlandback (AI SQL assistant) extension.
#
# Where this goes:
#   Superset's docker compose setup - copy this file to docker/pythonpath_dev/superset_config_docker.py
#   in your Superset checkout (Superset's own docker/pythonpath_dev/superset_config.py imports it last),
#   and put nltosqlandback-0.1.0.supx in docker/extensions-installed/. Then `docker compose up`.
#
#   Any other deployment - add everything below FEATURE_FLAGS to the superset_config.py that
#   SUPERSET_CONFIG_PATH points at, merge "ENABLE_EXTENSIONS": True into your own FEATURE_FLAGS, and set
#   EXTENSIONS_PATH to the folder holding the .supx.
#
#   This repository's own docker compose (development, the acceptance tests and the evals) -
#   dev/superset_config.py imports this file and adds what only development needs.
#
# The settings we recommend are in deploy/recommended.env, as environment variables: put its lines in
# Superset's environment (with Superset's compose setup, docker/.env-local). The plugin reads each
# NLSQL_* setting from the environment first, then from here. Only the API key has to be filled in; the
# commented-out settings below show the plugin's defaults.
import os

try:
    from superset_config import FEATURE_FLAGS  # noqa: E402
except ImportError:  # loaded on its own (dev/superset_config.py), not from Superset's superset_config
    FEATURE_FLAGS = {}

FEATURE_FLAGS = {
    **FEATURE_FLAGS,
    "ENABLE_EXTENSIONS": True,
}

# The folder Superset loads .supx files from (inside the container).
EXTENSIONS_PATH = "/app/docker/extensions-installed"

# --- The model --------------------------------------------------------------------------------------
# Any OpenAI-compatible endpoint works (OpenRouter, OpenAI, a local Ollama at http://host:11434/v1, ...).
# Put the key here, or leave this line as it is and set OPENROUTER_API_KEY in the container's
# environment (e.g. docker/.env-local) so it never sits in a file.
_API_KEY = os.environ.get("NLSQL_LLM_API_KEY") or os.environ.get("OPENROUTER_API_KEY", "sk-or-PUT-YOUR-KEY-HERE")

NLSQL_LLM_API_KEY = _API_KEY
# NLSQL_LLM_TIMEOUT_SECONDS = 600
# NLSQL_LLM_REQUEST_USAGE = True      # turn off if your endpoint rejects stream_options.include_usage
# NLSQL_LLM_USER_HEADER = "X-Superset-User-Name"  # send the Superset username with LLM/embedding calls
# NLSQL_LLM_THINKING = True            # thinking on or off; unset leaves the endpoint's default
# NLSQL_LLM_TEMPERATURE = 0.8          # these three are the defaults on OpenRouter (1.0 with thinking); other endpoints
# NLSQL_LLM_TOP_P = 0.95               # get none unless set, keeping their own; None sends none
# NLSQL_LLM_TOP_K = 64
# NLSQL_LLM_PROVIDER_ROUTING = {"quantizations": ["bf16"]}  # the default on OpenRouter; None for none
# NLSQL_LLM_RATE_LIMIT_RETRIES = 4     # retries for a rate-limited (429) call; 0 turns them off
# For an HTTPS endpoint that wants a client certificate (mutual TLS) and/or uses an in-house CA.
# Paths inside the container: Superset's compose file mounts its docker/ folder at /app/docker, so
# files put in docker/certs/ in the Superset checkout are at /app/docker/certs/. The embedding calls
# use the same ones unless NLSQL_EMBEDDING_CLIENT_CERT etc. are set.
# NLSQL_LLM_CLIENT_CERT = "/app/docker/certs/client.pem"   # PEM; may hold the key too
# NLSQL_LLM_CLIENT_KEY = "/app/docker/certs/client.key"    # the key, if it's a file of its own
# NLSQL_LLM_CLIENT_KEY_PASSWORD = os.environ.get("NLSQL_LLM_CLIENT_KEY_PASSWORD")  # only for an encrypted key
# NLSQL_LLM_CA_BUNDLE = "/app/docker/certs/ca.pem"         # trust only these CAs for the endpoint

# --- Embeddings (used with NLSQL_SEMANTIC_SCHEMA_ENABLED or NLSQL_SCHEMA_EMBEDDINGS) ----------------
# How tables and requests are embedded is NLSQL_EMBEDDING, in deploy/recommended.env. On a gateway
# that serves one model as two aliases, one for documents and one for queries (Cohere's embed v4 does
# this), name an alias for each side and no prefixes:
# NLSQL_EMBEDDING = {
#     "document": {"model": "<the model's search_document alias>"},
#     "query": {"model": "<the model's search_query alias>"},
# }
# Or as an env var on the pod, the same as JSON on one line:
# NLSQL_EMBEDDING='{"document": {"model": "<search_document alias>"}, "query": {"model": "<search_query alias>"}}'
# Or one Cohere model with no aliases: give the side as input_type, never nomic's text prefixes.
# NLSQL_EMBEDDING = {
#     "model": "<cohere-embed-v4-text's name>",
#     "document": {"extra": {"input_type": "search_document"}},
#     "query": {"extra": {"input_type": "search_query"}},
# }
# Interrogate each database again after changing the document side (model, prefix or extra).
NLSQL_EMBEDDING_API_KEY = _API_KEY
# The bundled semantic schema only describes Superset's example datasets. Leave this off for your own
# databases and use Interrogate DB in SQL Lab instead.
# NLSQL_SEMANTIC_SCHEMA_ENABLED = False
# NLSQL_SCHEMA_TOP_K = 8

# --- Interrogate DB ---------------------------------------------------------------------------------
# NLSQL_DB_INFO = True                         # read and use database structure and the data dictionary
# NLSQL_INTERROGATE_MAX_TABLES = 3000
# NLSQL_INTERROGATE_ON_FIRST_USE = True        # first panel open on an unread database reads it in the background
# NLSQL_INTERROGATE_CHECK_SECONDS = 3600       # how often a panel open looks for added and dropped tables
# NLSQL_INTERROGATE_LOCK_SECONDS = 1800        # one read of a database at a time; must outlast the longest
# NLSQL_SYSTEM_USER = "nlsql-system"           # read every database on a schedule as this user, not on panel open
# NLSQL_SYSTEM_READ_SCHEDULE = 3600            # seconds between those rounds; 0 for start-up only
# NLSQL_STRUCTURE_READ = "per_table"          # or "per_schema" / "per_database": a few catalog queries (Oracle, Trino)
# NLSQL_INTERROGATE_ROW_ESTIMATES = True       # one EXPLAIN (never run) per 60 tables
# NLSQL_INTERROGATE_DESCRIPTIONS = False       # also have the model describe tables (many more calls)
# NLSQL_INTERROGATE_SEARCH_WORDS = False       # model-written words per table, for matching requests without embeddings
# NLSQL_INTERROGATE_SCHEMAS = ["public"]       # only these schemas (default: all)
# NLSQL_INTERROGATE_EXCLUDE_SCHEMAS = [...]    # replaces the built-in list (information_schema, SYS, ...)
# NLSQL_SCHEMA_MAX_CHARS = 120000              # how much structure a prompt gets
# NLSQL_SCHEMA_EMBEDDINGS = False              # embed the tables, so a big database gets the closest ones
# NLSQL_TABLE_SELECTION = "embedding"          # or have a model pick from the closest - see table_selection.py
# NLSQL_TABLE_SELECTION_ALLOWED = [...]        # the options Admins may choose in the panel
# NLSQL_LLM_REASONING_ON = {"reasoning": {"enabled": True}}    # OpenRouter's; for the options with reasoning
# NLSQL_LLM_REASONING_OFF = {"reasoning": {"enabled": False}}
# NLSQL_DATA_DICTIONARY = {"schemas": {"table": "META.SCHEMA_DESCRIPTIONS",   # the site's own descriptions,
#     "columns": {"schema": "SCHEMA_NAME", "description": "DESCRIPTION"}}}     # per level (see data_dictionary.py)
# NLSQL_HIDE_CLEANSED_ORIGINALS = True         # leave NAME out where there's NAME_CLEANSED

# --- Generated SQL ----------------------------------------------------------------------------------
# NLSQL_VALIDATE_WITH_EXPLAIN = True           # plan (never run) every query the model writes
# NLSQL_EXPLAIN_TIMEOUT_SECONDS = 30
# NLSQL_FORMAT_GENERATED_SQL = True
# NLSQL_BREAKDOWN_LARGE_TABLE_ROWS = 1000000
# NLSQL_MARK_TERMS = True                     # highlight hard terms in explanations, meaning on hover
# Superset's own validator, which generated SQL must also pass when one is set for the engine:
# SQL_VALIDATORS_BY_ENGINE = {"postgresql": "PostgreSQLValidator"}

# --- Logging and tracing ----------------------------------------------------------------------------
# NLSQL_LLM_LOG_ENABLED = True                 # llm_call lines on the waxwing.nltosqlandback.llm_calls logger
# NLSQL_LLM_LOG_PROMPTS = False                # include prompt and response text in them
# NLSQL_LLM_LOG_FILE = "/app/superset_home/llm-calls.jsonl"
# NLSQL_PHOENIX_ENDPOINT = None               # Arize Phoenix or any OTLP/HTTP collector, e.g. http://phoenix:6006
# NLSQL_PHOENIX_PROJECT = "superset-sql-assistant"
# NLSQL_PHOENIX_API_KEY = None
# NLSQL_PHOENIX_HEADERS = {}
# NLSQL_PHOENIX_INCLUDE_PROMPTS = True
