"""One line saying which of the plugin's settings are in effect, logged when Superset loads the
backend. On a deployment it answers "is our config being read at all?" without a shell in the
container. It names hosts and models, never keys or other secrets.
"""

from __future__ import annotations

from typing import Any, Callable, Optional
from urllib.parse import urlparse

from . import data_dictionary, raw_schemas, schema_sources, settings, table_selection
from .embedding_provider import resolve_embedding_provider
from .llm_provider import resolve_llm_provider


def _host(url: str) -> str:
    return urlparse(url or "").hostname or url or "none"


def _part(name: str, read: Callable[[], Any]) -> str:
    try:
        return f"{name} {read()}"
    except Exception as ex:  # noqa: BLE001 - a bad setting is reported, not raised at start-up
        return f"{name} unreadable ({type(ex).__name__}: {str(ex)[:120]})"


def _model() -> str:
    llm = resolve_llm_provider()
    return f"{llm.model} at {_host(llm.base_url)}, key {'set' if llm.api_key else 'not set'}"


def _embeddings() -> str:
    embedding = resolve_embedding_provider()
    how = "; ".join(
        f"{side} {' and '.join(parts)}"
        for side, prefix, extra in (("tables", embedding.document_prefix, embedding.document_extra), ("requests", embedding.query_prefix, embedding.query_extra))
        if (parts := (["a prefix"] if prefix else []) + ([f"extra {', '.join(sorted(extra))}"] if extra else []))
    )
    sides = f" ({how})" if how else ""
    if embedding.query_model == embedding.model:
        return f"{embedding.model}{sides} at {_host(embedding.base_url)}"
    return f"{embedding.model} for tables, {embedding.query_model} for requests{sides}, at {_host(embedding.base_url)}"


def _dictionary() -> str:
    found: Optional[data_dictionary.Config] = data_dictionary.configured()
    return ", ".join(found.tables) if found else "none"


def summary() -> str:
    return "; ".join([
        _part("model", _model),
        _part("embeddings", _embeddings),
        _part("database info", lambda: "on" if settings.NLSQL_DB_INFO.value() else "off"),
        _part("schema sources", lambda: ", ".join(schema_sources.order()) or "none"),
        _part("raw schemas", lambda: f"skipped ({raw_schemas.suffix()})" if raw_schemas.suffix() else "read"),
        _part("structure read", lambda: settings.NLSQL_STRUCTURE_READ.value()),
        _part("table embeddings", lambda: "on" if settings.NLSQL_SCHEMA_EMBEDDINGS.value() else "off"),
        _part("search words", lambda: "on" if settings.NLSQL_INTERROGATE_SEARCH_WORDS.value() else "off"),
        _part("dictionary", _dictionary),
        _part("table selection", lambda: f"{table_selection.choice().name}, allowed {', '.join(table_selection.allowed())}"),
        _part("from the environment", _from_environment),
    ])


def _from_environment() -> str:
    """The settings read from the environment, and which of those a config setting was overridden by."""
    found = settings.set_names()
    env = found[settings.ENV]
    over = [name for name in env if name in found[settings.CONFIG]]
    text = ", ".join(env) or "none"
    if not over:
        return text
    differing = settings.differing()
    different = f"; different from config: {', '.join(differing)}" if differing else ""
    return f"{text} (over config: {', '.join(over)}{different})"
