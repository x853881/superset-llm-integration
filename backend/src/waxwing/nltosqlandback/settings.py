"""The plugin's settings (``NLSQL_*``). Each is read from an environment variable of the same name
first, then from Superset's config (``superset_config.py`` and whatever it imports), then the
plugin's default.

The environment comes first so a deployment can change a setting without touching its config
file: a restart, not a build. An environment variable is text, so it is read as the setting's type:

- true or false: ``true``, ``false``, ``yes``, ``no``, ``on``, ``off``, ``1`` or ``0``, any case;
- numbers: as written;
- lists: JSON (``["HR", "FINANCE"]``) or comma-separated (``HR,FINANCE``);
- dicts: JSON.

An empty variable counts as unset, except for a setting that is text, where it means "". A value
that can't be read as its type raises ValueError naming the setting, never the value, which may be
a key.

Each setting is declared once below, with its default, as an attribute named exactly as the
setting: ``settings.NLSQL_SCHEMA_TOP_K.value()``.

Superset's own settings (``SQL_MAX_ROW`` and so on) are read from its config as before.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Generic, Optional, TypeVar

from flask import current_app

ENV = "environment"
CONFIG = "config"

_PREFIX = "NLSQL_"
_TRUE = {"true", "yes", "on", "1"}
_FALSE = {"false", "no", "off", "0"}
_UNSET = object()

T = TypeVar("T")


class Setting(Generic[T]):
    """One of the plugin's settings. `kind` is the type an environment value is read as: the
    default's type unless given, and a tuple such as ``(str, dict)`` for a setting that may be
    either (JSON when the text starts with ``{`` or ``[``).

    `check`, if given, takes the setting's name and value, wherever it came from, and returns what
    `value()` gives, or raises ValueError. `replaces` names settings this one took over: any of them
    still set is an error, so an old config isn't quietly ignored."""

    def __init__(self, name: str, default: Any = None, kind: Any = None, check: Any = None, replaces: tuple[str, ...] = ()):
        self.name = name
        self.default = default
        self.kind = kind or (type(default) if default is not None else None)
        self.check = check
        self.replaces = replaces

    def value(self) -> T:
        """From the environment, else Superset's config (as it is there), else the default."""
        still_set = [name for name in self.replaces if name in os.environ or _config(name) is not _UNSET]
        if still_set:
            raise ValueError(f"{', '.join(still_set)} {'is' if len(still_set) == 1 else 'are'} set, but replaced by {self.name}")
        raw = os.environ.get(self.name)
        if raw is not None and (raw.strip() or self.kind is str):
            found = _parse(self.name, raw, self.kind)
        else:
            found = _config(self.name)
            found = self.default if found is _UNSET else found
        return self.check(self.name, found) if self.check else found

    def is_set(self) -> bool:
        """Whether the environment or Superset's config sets it, for a setting whose default depends
        on something else, such as the endpoint."""
        raw = os.environ.get(self.name)
        return (raw is not None and bool(raw.strip() or self.kind is str)) or _config(self.name) is not _UNSET

    def __repr__(self) -> str:
        return f"Setting({self.name!r})"


@dataclass(frozen=True)
class EmbeddingSide:
    """The model a side of an embedding search is embedded with, the text put before each input, and
    fields added to each request's body (Cohere's ``input_type``, say)."""

    model: str
    prefix: str = ""
    extra: dict = field(default_factory=dict, hash=False)


@dataclass(frozen=True)
class EmbeddingSides:
    """How tables (documents) and requests (queries) are embedded. Both must give vectors from the
    same model's space: one model with a different prefix for each, or a model's two aliases."""

    document: EmbeddingSide
    query: EmbeddingSide


_EMBEDDING_SHAPE = (
    '{"model": ...} for one model, or {"document": {"model": ...}, "query": {"model": ...}} for one each, '
    'with an optional "prefix" and "extra" for either side'
)


def _embedding_sides(name: str, value: Any) -> EmbeddingSides:
    """`value` as EmbeddingSides: a model at the top, or one in each side, never both. Errors name
    what's wrong with the shape, never a value."""
    if not isinstance(value, dict):
        raise ValueError(f"{name} should be {_EMBEDDING_SHAPE}")
    unknown = sorted(set(value) - {"model", "document", "query"})
    if "prefix" in unknown:
        raise ValueError(f"{name} has a \"prefix\" at the top: a prefix goes inside \"document\" or \"query\", for that side")
    if unknown:
        raise ValueError(f"{name} has keys it doesn't know ({', '.join(unknown)}): it should be {_EMBEDDING_SHAPE}")
    sides = {}
    for side in ("document", "query"):
        found = value.get(side, {})
        if not isinstance(found, dict):
            raise ValueError(f"{name}'s {side} should be an object, with any of \"model\", \"prefix\" and \"extra\"")
        unknown = sorted(set(found) - {"model", "prefix", "extra"})
        if unknown:
            raise ValueError(f"{name}'s {side} has keys it doesn't know ({', '.join(unknown)}): only \"model\", \"prefix\" and \"extra\"")
        extra = found.get("extra", {})
        if not isinstance(extra, dict):
            raise ValueError(f"{name}'s {side} extra should be an object of fields to add to each request, such as {{\"input_type\": ...}}")
        if {"model", "input"} & set(extra):
            raise ValueError(f"{name}'s {side} extra can't set \"model\" or \"input\": the model goes in \"model\"")
        sides[side] = found
    for where, text in [("model", value.get("model"))] + [
        (f"{side} {key}", sides[side].get(key)) for side in sides for key in ("model", "prefix")
    ]:
        if text is not None and not isinstance(text, str):
            raise ValueError(f"{name}'s {where} should be text")
    top = value.get("model") or ""
    own = {side: sides[side].get("model") or "" for side in sides}
    if top and any(own.values()):
        raise ValueError(f"{name} names a model at the top and for a side: use one or the other")
    if not top and not all(own.values()):
        missing = [side for side in own if not own[side]]
        if len(missing) == 2:
            raise ValueError(f"{name} names no model: it should be {_EMBEDDING_SHAPE}")
        raise ValueError(f"{name} names a model for one side but not the {missing[0]} side: name one for each, or one at the top")
    if not top and own["document"] == own["query"]:
        raise ValueError(
            f"{name} names the same model for both sides: use {{\"model\": ...}} at the top for one model, "
            "with a \"prefix\" or \"extra\" per side if it needs them, or give each side its own separate alias"
        )
    return EmbeddingSides(**{
        side: EmbeddingSide(model=top or own[side], prefix=sides[side].get("prefix") or "", extra=dict(sides[side].get("extra") or {}))
        for side in sides
    })


NLSQL_BREAKDOWN_LARGE_TABLE_ROWS = Setting("NLSQL_BREAKDOWN_LARGE_TABLE_ROWS", 1_000_000)
"""A table at least this big (by the planner's estimate) is worth a hint when the query joins or
filters it on a column no index starts with."""

NLSQL_DATA_DICTIONARY: Setting[Optional[dict]] = Setting("NLSQL_DATA_DICTIONARY", kind=dict)
NLSQL_DATA_DICTIONARY_COLUMNS: Setting[Optional[dict]] = Setting("NLSQL_DATA_DICTIONARY_COLUMNS", kind=dict)
NLSQL_DATA_DICTIONARY_MAX_ROWS = Setting("NLSQL_DATA_DICTIONARY_MAX_ROWS", 200_000)
NLSQL_DATA_DICTIONARY_TABLE = Setting("NLSQL_DATA_DICTIONARY_TABLE", "")
NLSQL_DB_INFO = Setting("NLSQL_DB_INFO", True)
NLSQL_DERIVED_COLUMN_SUFFIXES = Setting(
    "NLSQL_DERIVED_COLUMN_SUFFIXES",
    {"_CLEANSED": "cleansed", "_TRANSLITERATED": "transliterated", "_TRANSLATED": "translated"},
)

# nomic-embed-text was trained with these instruction prefixes and ranks poorly without them. They
# go with its name, so naming another model drops them.
NLSQL_EMBEDDING: Setting[EmbeddingSides] = Setting(
    "NLSQL_EMBEDDING",
    {"model": "nomic-embed-text", "document": {"prefix": "search_document: "}, "query": {"prefix": "search_query: "}},
    check=_embedding_sides,
    replaces=("NLSQL_EMBEDDING_MODEL", "NLSQL_EMBEDDING_DOCUMENT_PREFIX", "NLSQL_EMBEDDING_QUERY_PREFIX"),
)
NLSQL_EMBEDDING_API_KEY = Setting("NLSQL_EMBEDDING_API_KEY", "")
# host.docker.internal, not localhost: this code runs inside Superset's own container, and
# "localhost" there means the container itself, not the host machine Ollama is presumably running
# on. superset-r2's docker-compose.yml already wires up host.docker.internal:host-gateway for
# every service via extra_hosts - the same mechanism Superset itself uses to reach the host.
# The /v1 suffix is Ollama's OpenAI-compatible API mount, as opposed to its native /api/embeddings.
NLSQL_EMBEDDING_BASE_URL = Setting("NLSQL_EMBEDDING_BASE_URL", "http://host.docker.internal:11434/v1")
NLSQL_EMBEDDING_CA_BUNDLE: Setting[Optional[str]] = Setting("NLSQL_EMBEDDING_CA_BUNDLE")
NLSQL_EMBEDDING_CLIENT_CERT: Setting[Optional[str]] = Setting("NLSQL_EMBEDDING_CLIENT_CERT")
NLSQL_EMBEDDING_CLIENT_KEY: Setting[Optional[str]] = Setting("NLSQL_EMBEDDING_CLIENT_KEY")
NLSQL_EMBEDDING_CLIENT_KEY_PASSWORD: Setting[Optional[str]] = Setting("NLSQL_EMBEDDING_CLIENT_KEY_PASSWORD")

NLSQL_EXPLAIN_TIMEOUT_SECONDS = Setting("NLSQL_EXPLAIN_TIMEOUT_SECONDS", 30)
NLSQL_FORMAT_GENERATED_SQL = Setting("NLSQL_FORMAT_GENERATED_SQL", True)
NLSQL_HIDE_CLEANSED_ORIGINALS = Setting("NLSQL_HIDE_CLEANSED_ORIGINALS", True)

NLSQL_INTERROGATE_CHECK_SECONDS = Setting("NLSQL_INTERROGATE_CHECK_SECONDS", 3600)
NLSQL_INTERROGATE_DESCRIPTIONS = Setting("NLSQL_INTERROGATE_DESCRIPTIONS", False)
NLSQL_INTERROGATE_EXCLUDE_SCHEMAS: Setting[Optional[list]] = Setting("NLSQL_INTERROGATE_EXCLUDE_SCHEMAS", kind=list)
NLSQL_INTERROGATE_LOCK_SECONDS = Setting("NLSQL_INTERROGATE_LOCK_SECONDS", 1800)
NLSQL_INTERROGATE_MAX_TABLES = Setting("NLSQL_INTERROGATE_MAX_TABLES", 3_000)
NLSQL_INTERROGATE_ON_FIRST_USE = Setting("NLSQL_INTERROGATE_ON_FIRST_USE", True)
NLSQL_INTERROGATE_ROW_ESTIMATES = Setting("NLSQL_INTERROGATE_ROW_ESTIMATES", True)
NLSQL_INTERROGATE_SCHEMAS: Setting[Optional[list]] = Setting("NLSQL_INTERROGATE_SCHEMAS", kind=list)
NLSQL_INTERROGATE_SEARCH_WORDS = Setting("NLSQL_INTERROGATE_SEARCH_WORDS", False)

NLSQL_LLM_API_KEY = Setting("NLSQL_LLM_API_KEY", "")
# host.docker.internal, not localhost, as for NLSQL_EMBEDDING_BASE_URL; /v1 is Ollama's
# OpenAI-compatible API mount, as opposed to its native /api/generate.
NLSQL_LLM_BASE_URL = Setting("NLSQL_LLM_BASE_URL", "http://host.docker.internal:11434/v1")
NLSQL_LLM_CA_BUNDLE: Setting[Optional[str]] = Setting("NLSQL_LLM_CA_BUNDLE")
NLSQL_LLM_CLIENT_CERT: Setting[Optional[str]] = Setting("NLSQL_LLM_CLIENT_CERT")
NLSQL_LLM_CLIENT_KEY: Setting[Optional[str]] = Setting("NLSQL_LLM_CLIENT_KEY")
NLSQL_LLM_CLIENT_KEY_PASSWORD: Setting[Optional[str]] = Setting("NLSQL_LLM_CLIENT_KEY_PASSWORD")
NLSQL_LLM_LOG_ENABLED = Setting("NLSQL_LLM_LOG_ENABLED", True)
NLSQL_LLM_LOG_FILE: Setting[Optional[str]] = Setting("NLSQL_LLM_LOG_FILE")
NLSQL_LLM_LOG_PROMPTS = Setting("NLSQL_LLM_LOG_PROMPTS", False)
NLSQL_LLM_MODEL = Setting("NLSQL_LLM_MODEL", "gemma3:4b")
# These five default to None here; the code decides what unset means for each, since for some that
# depends on the endpoint (see llm_provider).
NLSQL_LLM_PROVIDER_ROUTING: Setting[Optional[dict]] = Setting("NLSQL_LLM_PROVIDER_ROUTING", kind=dict)
NLSQL_LLM_TEMPERATURE: Setting[Optional[float]] = Setting("NLSQL_LLM_TEMPERATURE", kind=float)
NLSQL_LLM_THINKING: Setting[Optional[bool]] = Setting("NLSQL_LLM_THINKING", kind=bool)
NLSQL_LLM_TOP_K: Setting[Optional[int]] = Setting("NLSQL_LLM_TOP_K", kind=int)
NLSQL_LLM_TOP_P: Setting[Optional[float]] = Setting("NLSQL_LLM_TOP_P", kind=float)
NLSQL_LLM_RATE_LIMIT_RETRIES = Setting("NLSQL_LLM_RATE_LIMIT_RETRIES", 4)
NLSQL_LLM_REASONING_OFF: Setting[Optional[dict]] = Setting("NLSQL_LLM_REASONING_OFF", kind=dict)
NLSQL_LLM_REASONING_ON: Setting[Optional[dict]] = Setting("NLSQL_LLM_REASONING_ON", kind=dict)
NLSQL_LLM_REQUEST_USAGE = Setting("NLSQL_LLM_REQUEST_USAGE", True)
# Generous because the floor is set by local inference, not by the network: a 12B
# model answering a ~4k-token schema-grounded prompt on an M-series laptop runs to
# several minutes, and a timeout shorter than that reads as a failed request when
# the model was in fact still working.
NLSQL_LLM_TIMEOUT_SECONDS = Setting("NLSQL_LLM_TIMEOUT_SECONDS", 600)
NLSQL_LLM_USER_HEADER = Setting("NLSQL_LLM_USER_HEADER", "")

NLSQL_MARK_TERMS = Setting("NLSQL_MARK_TERMS", True)

NLSQL_PHOENIX_API_KEY: Setting[Optional[str]] = Setting("NLSQL_PHOENIX_API_KEY")
NLSQL_PHOENIX_ENDPOINT: Setting[Optional[str]] = Setting("NLSQL_PHOENIX_ENDPOINT")
NLSQL_PHOENIX_HEADERS: Setting[Optional[dict]] = Setting("NLSQL_PHOENIX_HEADERS", kind=dict)
NLSQL_PHOENIX_INCLUDE_PROMPTS = Setting("NLSQL_PHOENIX_INCLUDE_PROMPTS", True)
NLSQL_PHOENIX_PROJECT = Setting("NLSQL_PHOENIX_PROJECT", "superset-sql-assistant")

NLSQL_RAW_SCHEMA_SUFFIX = Setting("NLSQL_RAW_SCHEMA_SUFFIX", "_RAW")

NLSQL_SCHEMA_EMBEDDINGS = Setting("NLSQL_SCHEMA_EMBEDDINGS", False)
NLSQL_SCHEMA_MAX_CHARS = Setting("NLSQL_SCHEMA_MAX_CHARS", 120_000)
NLSQL_SCHEMA_SOURCE = Setting("NLSQL_SCHEMA_SOURCE", ("inspector", "catalog", "dictionary", "datasets"))
NLSQL_SCHEMA_TOP_K = Setting("NLSQL_SCHEMA_TOP_K", 8)
NLSQL_SEMANTIC_SCHEMA_ENABLED = Setting("NLSQL_SEMANTIC_SCHEMA_ENABLED", False)
# Text, or a dict by Superset database name.
NLSQL_STRUCTURE_READ: Setting[Any] = Setting("NLSQL_STRUCTURE_READ", "per_table", kind=(str, dict))
NLSQL_STRUCTURE_TIMEOUT_SECONDS = Setting("NLSQL_STRUCTURE_TIMEOUT_SECONDS", 120)

NLSQL_SYSTEM_READ_SCHEDULE = Setting("NLSQL_SYSTEM_READ_SCHEDULE", 3600)
NLSQL_SYSTEM_USER = Setting("NLSQL_SYSTEM_USER", "")

NLSQL_TABLE_SELECTION = Setting("NLSQL_TABLE_SELECTION", "embedding")
NLSQL_TABLE_SELECTION_ALLOWED: Setting[Optional[list]] = Setting("NLSQL_TABLE_SELECTION_ALLOWED", kind=list)
NLSQL_TABLE_SELECTION_LOOKS = Setting("NLSQL_TABLE_SELECTION_LOOKS", 3)
NLSQL_TABLE_SELECTION_MAX = Setting("NLSQL_TABLE_SELECTION_MAX", 12)
NLSQL_TABLE_SELECTION_MAX_CHARS = Setting("NLSQL_TABLE_SELECTION_MAX_CHARS", 60_000)
NLSQL_TABLE_SELECTION_ROLES = Setting("NLSQL_TABLE_SELECTION_ROLES", ("Admin",))
NLSQL_TABLE_SELECTION_SHORTLIST = Setting("NLSQL_TABLE_SELECTION_SHORTLIST", 40)
NLSQL_TABLE_SELECTION_TOP_N = Setting("NLSQL_TABLE_SELECTION_TOP_N", 0)

NLSQL_VALIDATE_WITH_EXPLAIN = Setting("NLSQL_VALIDATE_WITH_EXPLAIN", True)

#: Every setting, by name.
ALL: dict[str, Setting] = {s.name: s for s in list(globals().values()) if isinstance(s, Setting)}
#: Every setting's name. One that is set but not here is reported at start-up, since it's most
#: likely a typo.
KNOWN = frozenset(ALL)
#: Settings that are gone, each with the one that replaced it.
REPLACED: dict[str, str] = {old: setting.name for setting in ALL.values() for old in setting.replaces}


def named(name: str) -> Setting:
    """The setting called `name`, for names put together in code (``f"{prefix}_CLIENT_CERT"``)."""
    return ALL[name]


def set_names() -> dict[str, list[str]]:
    """The names of the settings set in the environment (empty ones too) and in Superset's config,
    each sorted."""
    env = sorted(name for name in os.environ if name.startswith(_PREFIX))
    try:
        config = sorted(name for name in current_app.config if name.startswith(_PREFIX))
    except RuntimeError:
        config = []
    return {ENV: env, CONFIG: config}


def unknown() -> list[str]:
    """The NLSQL_ names set in either place that aren't settings, sorted."""
    found = set_names()
    return sorted({*found[ENV], *found[CONFIG]} - KNOWN - set(REPLACED))


def replaced() -> list[str]:
    """The settings set in either place that another has replaced, each with the one that did, sorted."""
    found = set_names()
    return [f"{name} (by {REPLACED[name]})" for name in sorted({*found[ENV], *found[CONFIG]} & set(REPLACED))]


def _config(name: str) -> Any:
    try:
        return current_app.config.get(name, _UNSET)
    except RuntimeError:  # outside an app context
        return _UNSET


def differing() -> list[str]:
    """The settings set in both the environment and Superset's config, to different values, by
    name. An environment value that can't be read counts as different."""
    names = []
    for name in set_names()[ENV]:
        setting = ALL.get(name)
        found = _config(name)
        if setting is None or found is _UNSET:
            continue
        raw = os.environ[name]
        if not raw.strip() and setting.kind is not str:
            continue
        try:
            env = _parse(name, raw, setting.kind)
        except ValueError:
            names.append(name)
            continue
        if _comparable(env) != _comparable(found):
            names.append(name)
    return sorted(names)


def _comparable(value: Any) -> Any:
    return list(value) if isinstance(value, (tuple, set, frozenset)) else value


def _parse(name: str, raw: str, kind: Any) -> Any:
    text = raw.strip()
    if isinstance(kind, tuple):
        if dict in kind and text.startswith("{"):
            kind = dict
        elif list in kind and text.startswith("["):
            kind = list
        else:
            kind = kind[0]
    try:
        if kind is None or kind is str:
            return raw if kind is str else text
        if kind is bool:
            if text.lower() in _TRUE:
                return True
            if text.lower() in _FALSE:
                return False
            raise ValueError
        if kind is int:
            return int(text)
        if kind is float:
            return float(text)
        if kind in (list, tuple, set, frozenset):
            items = json.loads(text) if text.startswith("[") else [part.strip() for part in text.split(",") if part.strip()]
            if not isinstance(items, list):
                raise ValueError
            return items
        if kind is dict:
            value = json.loads(text)
            if not isinstance(value, dict):
                raise ValueError
            return value
    except ValueError:
        pass
    raise ValueError(f"{name} in the environment isn't {_described(kind)}")


def _described(kind: Any) -> str:
    if kind is bool:
        return "true or false"
    if kind in (int, float):
        return "a number"
    if kind in (list, tuple, set, frozenset):
        return "a JSON list or comma-separated names"
    if kind is dict:
        return "a JSON object"
    return "readable"
