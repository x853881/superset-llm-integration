# Schema sources

A read (Interrogate DB, or the background read the first time the panel opens on a database)
starts by listing the database's schemas. Until now that was always Superset's own list, the one
SQL Lab's schema dropdown shows. If that came back empty, the read stopped with "no schemas".

Now `NLSQL_SCHEMA_SOURCE` names where the list can come from, tried in order. The first that finds
a schema to read is used.

## The sources

| Source | Where the list comes from | Tables too? | Needs |
|---|---|---|---|
| `inspector` | Superset's own listing, as SQL Lab's. On Oracle that's every user, even ones that own nothing. | No: Superset lists them, as before | nothing |
| `catalog` | The database's system views: Oracle's `all_tables` and `all_views`, Trino's `information_schema`. Only schemas holding a table the connection can see. Names and types, never rows. | Yes | Oracle or Trino |
| `dictionary` | The schemas and tables the data dictionary describes. Names come back lower case. | If the dictionary has a tables or columns level | `NLSQL_DATA_DICTIONARY` |
| `datasets` | The tables Superset has as datasets of the database (not virtual ones). Asks nothing of the database itself. | Yes | datasets in Superset |
| `named` | The schemas `NLSQL_INTERROGATE_SCHEMAS` lists, without asking the database. | No | `NLSQL_INTERROGATE_SCHEMAS` |

The default is `inspector,catalog,dictionary,datasets`. Set it as an env var or in the config: one
name, or a comma list. Names it doesn't know are logged and skipped.

Whichever source is used:
- the database's own schemas (`NLSQL_INTERROGATE_EXCLUDE_SCHEMAS`) and `NLSQL_INTERROGATE_SCHEMAS`
  filter its list, as before;
- the structure is read the same way (`NLSQL_STRUCTURE_READ`);
- each user still only sees the tables Superset's rules let them.

## What you'll see

When a read works, its progress says how many schemas it found, plus ", from catalog" (or
whichever) when it wasn't `inspector`, then how many tables. The log gets one line, counts only:

```
read of Oracle (read in full): 100 schemas from catalog (5 of its own left out), 374 tables, 1 views, 0 problems
```

When no source finds a schema, the read stops. Its message says what each source found, then
tries the ones not in the order and says what they found too ("Not tried: ..."). For example:

```
There are no schemas to read in Oracle. inspector: Superset lists none for this database: the
connection's user can't see any, or the database's connection settings are wrong. catalog: failed
(ORA-00942 ...). dictionary: there's no data dictionary (NLSQL_DATA_DICTIONARY). datasets:
Superset's datasets name none. Not tried: named: NLSQL_INTERROGATE_SCHEMAS names no schemas.
NLSQL_SCHEMA_SOURCE says which sources are tried, in order (now inspector, catalog, dictionary, datasets).
```

The message never names schemas, because whoever sees it may not be allowed to see them all. The
log has the names, in lines with `schema source` in them.

## In dev

Tables include views.

```
source       oracle             trino
             schemas  tables    schemas  tables
inspector    104      375       29       88
catalog      100      375       29       88
dictionary    99      372       28       85
datasets       0        0        0        0
```

## Embeddings

With `NLSQL_SCHEMA_EMBEDDINGS` on, a read also embeds every table (its names and descriptions), so a
database too big for one prompt gets the tables closest to each request. Without it, tables are
matched to the request by words, as now.

Each table is embedded as a document and each request as a query. Cohere's embed v4 needs to be told
which, and the model service does that with an alias per side. So the site wants one alias for each:

```python
NLSQL_EMBEDDING_BASE_URL = "<the model service's base URL, as NLSQL_LLM_BASE_URL>"
NLSQL_EMBEDDING_API_KEY = ""
NLSQL_EMBEDDING = {
    "document": {"model": "<cohere-embed-v4-text's search_document alias>"},
    "query": {"model": "<cohere-embed-v4-text's search_query alias>"},
}
NLSQL_SCHEMA_EMBEDDINGS = True
```

As env vars on the pod, `NLSQL_EMBEDDING` is the same as JSON on one line:

```yaml
- name: NLSQL_EMBEDDING
  value: '{"document": {"model": "<search_document alias>"}, "query": {"model": "<search_query alias>"}}'
```

This is a guess from what we've been told: the two models are `cohere-embed-v4-text` and
`cohere-embed-v4-multimodal`, each with aliases for `search_document`, `search_query`,
`classification` and `clustering`. Use the text model's `search_document` and `search_query` ones.

- **No key.** The key is set to empty so nothing is sent as a bearer token. The client certificate,
  CAs and the user header (`NLSQL_LLM_USER_HEADER`) are the LLM's unless the embedding's own are set.
- **No prefixes.** The aliases do that job, and Cohere doesn't read text prefixes anyway: nomic's
  `search_document: ` and `search_query: ` would just be extra words in every request. A prefix per
  side is only for a model trained to read one, like nomic (both sides) or qwen (requests only).
- **No aliases?** If the model service serves `cohere-embed-v4-text` as one model, tell it the side
  with Cohere's `input_type`, added to each request's body by `"extra"`:

  ```python
  NLSQL_EMBEDDING = {
      "model": "<cohere-embed-v4-text's name on the model service>",
      "document": {"extra": {"input_type": "search_document"}},
      "query": {"extra": {"input_type": "search_query"}},
  }
  ```

  Without it, both sides get whatever `input_type` the service uses when none is sent, which nobody
  has checked. Whether the service passes `input_type` through is unchecked too.
- **A wrong setting is refused** with a message saying what's wrong: a model at the top and on a
  side, a model on one side only, the same model on both sides, or an unknown key. Reads and prompts
  carry on without embeddings.
- **Read again after changing the document side** (its alias, prefix or extra). Vectors are kept by
  how they were made, so tables embedded another way aren't used.
- **Long tables.** The model takes 8k tokens per text. A very wide table with described columns
  could go over (300 columns at ~100 characters each is close). What the model service does then is
  unknown; if it refuses, that batch of 32 tables fails and the read says so under its problems.

When it works, the start-up line says `embeddings <document alias> for tables, <query alias> for
requests, at <host>`, and a read's progress shows how many tables were embedded.

## Also in this build

- **Env vars win over the config file**, for every `NLSQL_` setting. The start-up line lists the
  ones from the environment, and a warning names any that differ from the config. An env var
  that's set but empty counts for text settings: an empty `NLSQL_LLM_USER_HEADER` means no header.
  A value that can't be read (bad JSON, "maybe" for true/false) gives an error naming the setting,
  never the value.
- **Schema-level access now shows all a schema's tables.** Superset only honours schema access
  when it's asked one schema at a time. The plugin asked for many at once, so someone granted
  whole schemas saw only the tables that were datasets. It now asks one schema at a time, as SQL
  Lab does.
- **Raw schemas aren't read.** A schema ending in `_RAW` (any case) is passed over when the schema
  without it is there too, so the model works from `FOO`'s tables, never `FOO_RAW`'s, and a read
  has less to do. A `_RAW` schema with no partner is read as usual.
  `NLSQL_RAW_SCHEMA_SUFFIX` sets the suffix, and blank reads every schema. The start-up line says
  `raw schemas skipped (_RAW)`, and a read's progress and log line say how many were left out.
  Someone who can see `FOO_RAW` but not `FOO` gets neither schema's tables; a blank suffix fixes
  that.
- **The bundled semantic schema only applies to Superset's examples database.**
- **`NLSQL_EMBEDDING` replaces `NLSQL_EMBEDDING_MODEL` and the two prefix settings** (see
  Embeddings). If any of the old three is still set, embeddings stop, and a start-up warning names it
  ("Replaced AI Assistant settings, still set"). Reads and the schema sources work either way, so
  this only matters when trying embeddings.
