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
    if embedding.query_model == embedding.model:
        return f"{embedding.model} at {_host(embedding.base_url)}"
    return f"{embedding.model} for tables, {embedding.query_model} for requests, at {_host(embedding.base_url)}"


def _dictionary() -> str:
    found: Optional[data_dictionary.Config] = data_dictionary.configured()
    return ", ".join(found.tables) if found else "none"


def _on(setting: settings.Setting) -> str:
    return "on" if setting.value() else "off"


def summary() -> str:
    return "; ".join([
        _part("model", _model),
        _part("embeddings", _embeddings),
        _part("database info", lambda: _on(settings.NLSQL_DB_INFO)),
        _part("schema sources", lambda: ", ".join(schema_sources.order()) or "none"),
        _part("raw schemas", lambda: f"skipped ({raw_schemas.suffix()})" if raw_schemas.suffix() else "read"),
        _part("structure read", lambda: settings.NLSQL_STRUCTURE_READ.value()),
        _part("table embeddings", lambda: _on(settings.NLSQL_SCHEMA_EMBEDDINGS)),
        _part("search words", lambda: _on(settings.NLSQL_INTERROGATE_SEARCH_WORDS)),
        _part("dictionary", _dictionary),
        _part("table selection", lambda: f"{table_selection.choice().name}, allowed {', '.join(table_selection.allowed())}"),
        _part("from the environment", _from_environment),
        *_unknown(),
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


def _unknown() -> list[str]:
    found = settings.set_names()
    set_anywhere = {*found[settings.ENV], *found[settings.CONFIG]}
    replaced = sorted(set_anywhere & set(settings.REPLACED))
    unknown = sorted(set_anywhere - settings.KNOWN - set(settings.REPLACED))
    return [
        *([f"replaced settings, still set: {', '.join(f'{name} (by {settings.REPLACED[name]})' for name in replaced)}"] if replaced else []),
        *([f"unknown settings, ignored: {', '.join(unknown)}"] if unknown else []),
    ]
