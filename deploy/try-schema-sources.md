# Trying the schema sources

If Superset's own schema list comes back empty, a read now tries other places for it. These steps
check whether that works on a deployment. More detail is in [schema-sources.md](schema-sources.md).

1. Build and deploy as usual. Last week's config and env vars are fine, with one exception: take
   out `NLSQL_EMBEDDING_MODEL`, `NLSQL_EMBEDDING_DOCUMENT_PREFIX` and `NLSQL_EMBEDDING_QUERY_PREFIX`
   if they're set. `NLSQL_EMBEDDING` replaces them, and while any is set, embeddings stop. To try
   embeddings as well, see the end.
2. In the Superset log, find the `AI Assistant backend loaded` line and check:
   - it says `schema sources inspector, catalog, dictionary, datasets`;
   - it says `raw schemas skipped (_RAW)`;
   - `from the environment` lists the env vars you expect. Env vars now win over the config file.
     If there's a warning that settings are "in both the environment and Superset's config, with
     different values", check each one it names, especially any set to empty.
3. Open the panel on the database. A read starts on its own the first time, or press
   **Read the database** / **Read again**. Its progress says how many schemas it found, how many
   raw ones it left out, and where from if it wasn't Superset's own list, then how many tables.
4. Send back:
   - the `read of ...` line from the log if it worked;
   - if it stopped, the whole message, plus any log lines with `schema source` or
     `There are no schemas to read`;
   - which engine the database is, if it isn't Oracle or Trino.

Notes:
- To try one source on its own, set `NLSQL_SCHEMA_SOURCE` on the pod (e.g. `catalog`, or a comma
  list for an order) and restart. The options are `inspector`, `catalog`, `dictionary`, `datasets`
  and `named`.
- `catalog` only works on Oracle and Trino.
- Messages in the panel never name schemas. The log does.
- A schema ending in `_RAW` isn't read when the schema without it is there too, so the model only
  sees `FOO`'s tables, never `FOO_RAW`'s. A `_RAW` schema with no partner is read as usual. To read
  every schema, set `NLSQL_RAW_SCHEMA_SUFFIX` to blank (or to another suffix if it isn't `_RAW`).
- Someone who can see `FOO_RAW` but not `FOO` gets neither schema's tables, because the raw one
  isn't read. If that matters, set the suffix to blank.

## Embeddings (optional, once the above works)

A guess at the site's settings: the model service's two aliases of `cohere-embed-v4-text`, one for
tables (`search_document`) and one for requests (`search_query`). Fill in the base URL and the
alias names. No key, as for the LLM: the client certificate and the user header are shared with it.

Docker (`superset_config_docker.py`):

```python
NLSQL_EMBEDDING_BASE_URL = "<the model service's base URL, as NLSQL_LLM_BASE_URL>"
NLSQL_EMBEDDING_API_KEY = ""
NLSQL_EMBEDDING = {
    "document": {"model": "<cohere-embed-v4-text's search_document alias>"},
    "query": {"model": "<cohere-embed-v4-text's search_query alias>"},
}
NLSQL_SCHEMA_EMBEDDINGS = True
```

Kubernetes (env vars on the pod):

```yaml
- name: NLSQL_EMBEDDING_BASE_URL
  value: "<the model service's base URL>"
- name: NLSQL_EMBEDDING_API_KEY
  value: ""
- name: NLSQL_EMBEDDING
  value: '{"document": {"model": "<search_document alias>"}, "query": {"model": "<search_query alias>"}}'
- name: NLSQL_SCHEMA_EMBEDDINGS
  value: "true"
```

Then restart, check the start-up line says `embeddings <document alias> for tables, <query alias>
for requests`, and press **Read again**. The read's progress has an embedding step; if it fails, the
read still finishes and lists why under its problems. Send back the start-up line and that message.
