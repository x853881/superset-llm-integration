"""Resolves which embedding backend to talk to, and how to reach it.

Mirrors ``llm_provider.py``'s shape: always speaks the OpenAI-compatible
embeddings API. Every embedding is one side of a search - a table stored as a document, or a
request as a query - so ``NLSQL_EMBEDDING`` says how each side is embedded (see `settings`):

    # Default: local Ollama running nomic-embed-text, which wants a prefix on each side
    NLSQL_EMBEDDING_BASE_URL = "http://host.docker.internal:11434/v1"
    NLSQL_EMBEDDING = {"model": "nomic-embed-text",
                       "document": {"prefix": "search_document: "}, "query": {"prefix": "search_query: "}}

    # A model with an alias per side, such as Cohere's embed v4 behind an OpenAI-compatible gateway
    NLSQL_EMBEDDING = {"document": {"model": "embed-v4-search-document"},
                       "query": {"model": "embed-v4-search-query"}}
    NLSQL_EMBEDDING_API_KEY = "..."  # or set NLSQL_EMBEDDING_API_KEY in the environment

The Superset user goes with embedding calls too when ``NLSQL_LLM_USER_HEADER`` is set (see
``llm_provider.py``) - there is no separate setting, since the two are usually the same gateway.
For the same reason the client certificate and CA settings (``NLSQL_EMBEDDING_CLIENT_CERT`` and so
on, see ``tls.py``) each fall back to the LLM's.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import settings
from .llm_provider import user_header_name
from .tls import TlsSettings, tls_settings, warn_if_unused


@dataclass(frozen=True)
class EmbeddingProvider:
    #: The document side's model: tables are embedded, and their vectors kept, with this one.
    model: str
    base_url: str
    api_key: str = ""
    document_prefix: str = ""
    query_prefix: str = ""
    #: The query side's model, when it isn't `model`: the same model's query alias, say.
    query_model: str = ""
    #: The header the Superset user is sent as - empty for none (see `NLSQL_LLM_USER_HEADER`).
    user_header: str = ""
    #: The client certificate and CAs for an HTTPS endpoint (see `tls.py`).
    tls: TlsSettings = TlsSettings()


def resolve_embedding_provider() -> EmbeddingProvider:
    sides = settings.NLSQL_EMBEDDING.value()
    base_url = settings.NLSQL_EMBEDDING_BASE_URL.value()
    api_key = settings.NLSQL_EMBEDDING_API_KEY.value()
    llm_tls = tls_settings("NLSQL_LLM")
    own = tls_settings("NLSQL_EMBEDDING")
    # The LLM's, unless any of the embedding's own are set - so an error names what was actually set.
    tls = tls_settings("NLSQL_EMBEDDING", fallback=llm_tls) if own.configured or own.key_password else llm_tls
    if own.configured:
        warn_if_unused(tls, base_url)
    return EmbeddingProvider(
        model=sides.document.model,
        base_url=base_url,
        api_key=api_key,
        document_prefix=sides.document.prefix,
        query_prefix=sides.query.prefix,
        query_model=sides.query.model,
        user_header=user_header_name(),
        tls=tls,
    )
