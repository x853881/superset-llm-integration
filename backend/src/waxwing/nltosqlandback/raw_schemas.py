"""Schemas kept beside a curated copy of themselves, which a read passes over.

Some sites keep schemas in pairs: ``FOO``, the curated one users are meant to use, and ``FOO_RAW``,
the data as it arrived. ``NLSQL_RAW_SCHEMA_SUFFIX`` (``_RAW`` unless set) names the suffix. A schema
ending in it isn't read when the schema without it is to be read too, so its tables are never
offered to the model or embedded; a ``BAR_RAW`` with no ``BAR`` is read as usual, and so is one
``NLSQL_INTERROGATE_SCHEMAS`` names. Names are matched ignoring case. Set it blank to read every
schema.
"""

from __future__ import annotations

from typing import Iterable

from . import settings


def suffix() -> str:
    return (settings.NLSQL_RAW_SCHEMA_SUFFIX.value() or "").strip()


def hidden(schemas: Iterable[str]) -> set[str]:
    """The schemas of `schemas` that are the raw copy of another of them."""
    ending = suffix().casefold()
    schemas = list(schemas)
    if not ending:
        return set()
    named = {str(name).casefold() for name in settings.NLSQL_INTERROGATE_SCHEMAS.value() or []}
    folded = {schema.casefold() for schema in schemas}
    return {
        schema for schema in schemas
        if len(schema) > len(ending) and schema.casefold().endswith(ending)
        and schema.casefold()[: -len(ending)] in folded
        and schema.casefold() not in named
    }
