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

If the model service has no aliases, only `cohere-embed-v4-text` itself, give the side as Cohere's
`input_type` instead, and no prefixes (Cohere reads none):

```python
NLSQL_EMBEDDING = {
    "model": "<cohere-embed-v4-text's name on the model service>",
    "document": {"extra": {"input_type": "search_document"}},
    "query": {"extra": {"input_type": "search_query"}},
}
```

Then restart, check the start-up line says `embeddings <document alias> for tables, <query alias>
for requests`, and press **Read again**. The read's progress has an embedding step; if it fails, the
read still finishes and lists why under its problems. Send back the start-up line and that message.

## If embeddings fail with a certificate error

Each embedding call now logs what it was made with: a block starting `embedding call:` at INFO the
first time each setup is used, and `embedding call failed:` at WARNING, with the error, every time a
call fails. It's in the Superset (pod) log, not the panel: when a read's embedding step fails, the
panel's message says to look there. If the panel doesn't say so, the build is older than this. The
block never shows a key. It has:
- the URL, model, extra fields and the size of the input;
- the headers sent (the user header and its value, and whether a key went);
- the client certificate and key files, and which setting each came from;
- the certificates the client certificate file sends, and who issued each;
- what it trusts: the CA bundle file and the certificates in it, or the default it fell back to;
- any proxy, and the proxy and CA environment variables that are set;
- how it differs from the LLM calls, which work;
- versions of Python, OpenSSL, requests, urllib3 and certifi;
- a curl command for the same call, with the input cut down to `test`. Add `-v` to see the
  handshake. A key, if there is one, is left as `$NLSQL_EMBEDDING_API_KEY`, and an encrypted key's
  password as `$KEY_PASSWORD`.
- On a failure, the error, and when the certificate wasn't trusted, who the certificate the server
  presented is for and who issued it. That comes from a second handshake that sends nothing.
- When the model service turned us down with a TLS alert, what the alert means.

Send back the whole WARNING block.

### `tlsv1 alert unknown ca`

This one is the model service turning down our client certificate, not us turning down its
certificate: it doesn't know the CA that issued ours. The CA bundle, the system's store and the
proxy settings below don't come into it. Look at:

1. **"differs from the LLM calls".** If the embeddings URL is on another host or port than the LLM's,
   it's probably a different TLS endpoint that accepts other client CAs. If the LLM calls work with
   the same certificate, this is the likeliest cause, and it's for whoever runs the model service:
   add our CA there, or give us the embeddings URL on the same endpoint as the LLM's.
2. **"client certificate".** If it names `NLSQL_EMBEDDING_CLIENT_CERT`, the embedding calls send a
   different certificate from the LLM calls.
3. **"client certificate sends".** If the file holds only our certificate and no intermediate, the
   service has to know our issuer itself. Putting the intermediate in the file after our
   certificate may fix it.

To see which CAs the service accepts for client certificates, run this in the pod, once for the
embeddings host and once for the LLM's, and compare with "client certificate sends":

```bash
openssl s_client -connect <host>:443 -servername <host> -cert <client cert file> -key <key file> </dev/null 2>&1 | sed -n '/Acceptable client certificate CA names/,/^Requested/p'
```

### `certificate verify failed`

This one is us not trusting the model service's certificate. Things to look for:

1. **A proxy.** The embedding calls use the proxy environment variables (`HTTPS_PROXY`, `NO_PROXY`).
   The LLM calls never use a proxy. If the block shows a proxy, the call goes through it, and a proxy
   that inspects HTTPS shows its own certificate, which the model service's CA didn't sign. The
   "server's certificate ... issued by" part says whose it is. Fix: add the model service's host to
   `NO_PROXY` on the pod.
2. **No CA bundle set.** With no `NLSQL_LLM_CA_BUNDLE` and no client certificate set in the
   plugin's settings, the embedding calls trust only the `certifi` bundle that comes with requests,
   not the system's store. The LLM calls do use the system's store. So a CA added to the image's
   system store is trusted by one and not the other. The block says "requests' bundle only" when
   this happens. Fix: set `NLSQL_LLM_CA_BUNDLE` (or `NLSQL_EMBEDDING_CA_BUNDLE`) to a PEM file with
   the CA, or set `REQUESTS_CA_BUNDLE`.
3. **Another host.** If `NLSQL_EMBEDDING_BASE_URL` isn't on the same host as `NLSQL_LLM_BASE_URL`,
   its certificate may come from another CA, or come without its intermediate. Compare the issuer
   with the certificates listed under "trusts". Fix: a bundle with that CA, and any intermediates.
4. **Different settings.** `NLSQL_EMBEDDING_CA_BUNDLE` and the other `NLSQL_EMBEDDING_` certificate
   settings, when set, replace the LLM's. The block names the setting each file came from.

## Where a read is kept

A read's result (the schemas, tables, columns and descriptions, and the table embeddings) is saved
in Superset's own metadata database, in its `key_value` table. There's one entry per database (and
catalog). The table vectors are spread over up to 256 more entries shared by every database, each
vector kept under its table's description and the model. Nothing is kept on the pod's disk.

- It survives restarts and redeploys, as long as Superset's metadata database does, as it does on a
  normal deployment.
- Every pod reads the same entries, so one read serves them all. Each pod keeps its own copy in
  memory for up to a minute, so another pod can be up to a minute behind after a read.
- **Read again** replaces a database's entry. Vectors are only made for tables whose description
  or model is new; after a change of model the old vectors stay in the table but aren't used.
- If the save fails, the log has `could not save the schema description`, and the read only lasts
  until that process restarts.
