"""Where a database read gets its list of schemas, and of the tables in each (``NLSQL_SCHEMA_SOURCE``).

Superset lists a database's schemas with the SQLAlchemy inspector, as SQL Lab's dropdown does. When
that lists none, the same list may be found elsewhere:

- ``inspector``: Superset's own listing, as SQL Lab's (the default, and the only one before).
- ``catalog``: the database's system views - Oracle's ``all_tables`` and ``all_views``, Trino's
  ``information_schema`` - which name the schemas holding a table the connection can see. Oracle
  and Trino only. Names and types, never rows.
- ``dictionary``: the schemas and tables the data dictionary (``NLSQL_DATA_DICTIONARY``) describes.
- ``datasets``: the tables Superset has as datasets of the database. Asks nothing of the database.
- ``named``: the schemas ``NLSQL_INTERROGATE_SCHEMAS`` names, without listing any.

The setting is one name, or several tried in order: the first that finds a schema to read is used.
A source that names schemas but not their tables leaves the tables to Superset's listing. Every
source's schemas go through the same filters (the database's own schemas, ``NLSQL_INTERROGATE_SCHEMAS``,
raw copies of other schemas),
and what each user may see is narrowed by Superset's rules when the knowledge is used, whichever
source found it.

When none finds one, every source is tried and what each found is said, so one deployment shows
which work. Schema names go only to the log: the person told may not be allowed to see them all.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from . import bulk_structure, data_dictionary, raw_schemas, settings, superset_db
from .superset_db import DatabaseInfo

logger = logging.getLogger(__name__)

#: Tables per schema: (name, "table" | "view").
Tables = dict[str, list[tuple[str, str]]]


class NotAvailable(Exception):
    """The source can't be used here: not set up, or not for this engine. The message says why."""


@dataclass
class Found:
    """What `find` found: the schemas to read, the tables of those whose tables the source listed,
    and which source it was."""

    source: Optional[str]
    schemas: list[str] = field(default_factory=list)
    tables: Tables = field(default_factory=dict)
    #: How many of the database's own schemas were passed over.
    skipped: int = 0
    #: How many raw copies of other schemas were passed over (see ``raw_schemas``).
    raw: int = 0
    #: When nothing was found: what every source found, as sentences.
    why: str = ""


@dataclass(frozen=True)
class _Source:
    #: How its findings read in a sentence: "The catalog lists" ...
    lister: str
    schemas: Callable[[DatabaseInfo, Optional[str]], list[str]]
    #: The tables of `schemas` it can list; those it leaves out are listed by Superset.
    tables: Callable[[DatabaseInfo, Optional[str], list[str]], Tables]


def order() -> list[str]:
    """The sources to try, in order, as ``NLSQL_SCHEMA_SOURCE`` names them. Unknown names are
    logged and left out."""
    given = settings.NLSQL_SCHEMA_SOURCE.value() or []
    if isinstance(given, str):
        given = given.split(",")
    names = [str(name).strip().lower() for name in given if str(name).strip()]
    unknown = [name for name in names if name not in SOURCES]
    if unknown:
        logger.warning("NLSQL_SCHEMA_SOURCE names %s, which aren't sources - it can be %s", unknown, ", ".join(SOURCES))
    return list(dict.fromkeys(name for name in names if name in SOURCES))


def find(database: DatabaseInfo, catalog: Optional[str]) -> Found:
    """The schemas of `database` to read, from the first source in `order` that finds any. With
    none, every source has been tried and `why` says what each found."""
    tried = order()
    results: dict[str, str] = {}
    for name in tried:
        found = _try(name, database, catalog, results)
        if found is not None:
            return found
    for name in SOURCES:
        if name not in results:
            _try(name, database, catalog, results)
    where = f" in catalog {catalog}" if catalog else ""
    logger.warning("%s%s: no schema source found a schema to read (tried %s): %s",
                   database.name, where, ", ".join(tried) or "none", " ".join(results.values()))
    lines = [results[name] for name in tried] + [f"Not tried: {results[name]}" for name in SOURCES if name not in tried]
    return Found(source=None, why=" ".join(
        lines + ["NLSQL_SCHEMA_SOURCE says which sources are tried, in order"
                 + (f" (now {', '.join(tried)})." if tried else " (now none it knows).")]
    ))


def _try(name: str, database: DatabaseInfo, catalog: Optional[str], results: dict[str, str]) -> Optional[Found]:
    source = SOURCES[name]
    where = f" in catalog {catalog}" if catalog else ""
    try:
        names = source.schemas(database, catalog)
    except NotAvailable as ex:
        results[name] = f"{name}: {ex}"
        return None
    except Exception as ex:  # noqa: BLE001 - one failing source mustn't stop the others being tried
        logger.warning("%s: schema source %s failed: %s", database.name, name, ex)
        results[name] = f"{name}: failed ({_brief(ex)})."
        return None
    schemas, skipped = superset_db.wanted_schemas(names)
    raw = raw_schemas.hidden(schemas)
    if raw:
        logger.info("%s: schema source %s found raw copies, not read: %s", database.name, name, sorted(raw))
        schemas = [schema for schema in schemas if schema not in raw]
    if not schemas:
        if names:
            logger.warning("%s: schema source %s found %s", database.name, name, sorted({str(n) for n in names}))
        results[name] = f"{name}: " + superset_db.why_none_kept(database, source.lister, names, where)
        return None
    try:
        tables = {schema: listed for schema, listed in source.tables(database, catalog, schemas).items() if schema in schemas}
    except Exception as ex:  # noqa: BLE001 - Superset lists the tables instead
        logger.warning("%s: schema source %s found schemas but couldn't list their tables, so Superset will: %s", database.name, name, ex)
        tables = {}
    results[name] = f"{name}: found {len(schemas)} schema{'s' if len(schemas) != 1 else ''} to read."
    return Found(source=name, schemas=schemas, tables=tables, skipped=skipped, raw=len(raw))


def _brief(ex: Exception) -> str:
    text = " ".join(str(ex).split()) or type(ex).__name__
    return text if len(text) <= 160 else text[:157] + "..."


def _none(_database: DatabaseInfo, _catalog: Optional[str], _schemas: list[str]) -> Tables:
    return {}


# --- inspector ---------------------------------------------------------------------------------


def _inspector_schemas(database: DatabaseInfo, catalog: Optional[str]) -> list[str]:
    return list(database.model.get_all_schema_names(catalog=catalog, force=True) or [])


# --- catalog -----------------------------------------------------------------------------------


def _catalog_dialect(database: DatabaseInfo) -> str:
    dialect = (database.dialect or "").lower()
    if dialect not in ("oracle", "trino"):
        raise NotAvailable(f"there are no catalog queries for {database.dialect or database.backend}.")
    return dialect


def _rows(run: bulk_structure.Runner, sql: str) -> list[tuple[Any, ...]]:
    rows, truncated = run(sql)
    if truncated:
        raise bulk_structure.TooManyRows(sql)
    return rows


def _trino_info(catalog: Optional[str], view: str) -> str:
    return f'"{catalog.replace(chr(34), chr(34) * 2)}".information_schema.{view}' if catalog else f"information_schema.{view}"


def _catalog_schemas(database: DatabaseInfo, catalog: Optional[str]) -> list[str]:
    dialect = _catalog_dialect(database)
    run = bulk_structure.superset_runner(database, catalog)
    if dialect == "oracle":
        sql = "SELECT DISTINCT owner FROM all_tables UNION SELECT DISTINCT owner FROM all_views"
        return [bulk_structure._sqlalchemy_name(str(owner)) for (owner,) in _rows(run, sql)]
    return [str(schema) for (schema,) in _rows(run, f"SELECT schema_name FROM {_trino_info(catalog, 'schemata')}")]


def _catalog_tables(database: DatabaseInfo, catalog: Optional[str], schemas: list[str]) -> Tables:
    """The tables and views of `schemas`, a group of schemas a query. A group whose result is cut
    short is left to Superset's listing."""
    dialect = _catalog_dialect(database)
    run = bulk_structure.superset_runner(database, catalog)
    found: Tables = {}
    for group in bulk_structure.groups("per_database", schemas):
        if dialect == "oracle":
            owners = bulk_structure._literals([bulk_structure._oracle_name(schema) for schema in group])
            sql = (f"SELECT owner, table_name, 'table' FROM all_tables WHERE owner IN ({owners}) "
                   f"UNION ALL SELECT owner, view_name, 'view' FROM all_views WHERE owner IN ({owners})")
        else:
            sql = (f"SELECT table_schema, table_name, CASE WHEN table_type = 'VIEW' THEN 'view' ELSE 'table' END "
                   f"FROM {_trino_info(catalog, 'tables')} WHERE table_schema IN ({bulk_structure._literals(group)})")
        try:
            rows = _rows(run, sql)
        except bulk_structure.TooManyRows:
            logger.info("%s: too many tables to list from the catalog for %d schemas - Superset lists them", database.name, len(group))
            continue
        grouped: dict[str, dict[str, str]] = {schema: {} for schema in group}
        for schema, name, kind in rows:
            if dialect == "oracle":
                schema, name = bulk_structure._sqlalchemy_name(str(schema)), bulk_structure._sqlalchemy_name(str(name))
            grouped.setdefault(str(schema), {}).setdefault(str(name), str(kind))
        for schema, tables in grouped.items():
            found[schema] = sorted(tables.items())
    return found


# --- dictionary --------------------------------------------------------------------------------


def _dictionary(database: DatabaseInfo, catalog: Optional[str]) -> data_dictionary.DataDictionary:
    if data_dictionary.configured() is None:
        raise NotAvailable("there's no data dictionary (NLSQL_DATA_DICTIONARY).")
    dictionary, problems = data_dictionary.read(database, catalog)
    if dictionary is None:
        raise RuntimeError("; ".join(problems) or "the data dictionary couldn't be read")
    return dictionary


def _dictionary_schemas(database: DatabaseInfo, catalog: Optional[str]) -> list[str]:
    dictionary = _dictionary(database, catalog)
    return sorted({*dictionary.schemas, *(schema for schema, _ in dictionary.tables), *(schema for schema, _, _ in dictionary.columns)})


def _dictionary_tables(database: DatabaseInfo, catalog: Optional[str], schemas: list[str]) -> Tables:
    """The tables the dictionary describes, for the schemas whose tables it describes at all."""
    dictionary = _dictionary(database, catalog)
    found: dict[str, set[str]] = {}
    for schema, table in [*dictionary.tables, *((schema, table) for schema, table, _ in dictionary.columns)]:
        found.setdefault(schema, set()).add(table)
    return {schema: [(table, "table") for table in sorted(tables)] for schema, tables in found.items()}


# --- datasets ----------------------------------------------------------------------------------


def _datasets(database: DatabaseInfo, catalog: Optional[str]) -> dict[str, set[str]]:
    """The physical datasets of `database`, by schema - a dataset with no schema is in the default one."""
    try:
        from superset import db
        from superset.connectors.sqla.models import SqlaTable
    except Exception as ex:  # noqa: BLE001 - no host (tests, tools)
        raise NotAvailable("Superset's datasets can't be read here.") from ex
    query = db.session.query(SqlaTable).filter(SqlaTable.database_id == database.id, SqlaTable.sql.is_(None))
    if catalog and hasattr(SqlaTable, "catalog"):
        query = query.filter(SqlaTable.catalog == catalog)
    default = None
    found: dict[str, set[str]] = {}
    for dataset in query:
        schema = dataset.schema
        if not schema:
            default = default or superset_db.default_schema(database, catalog)
            schema = default
        if schema:
            found.setdefault(str(schema), set()).add(str(dataset.table_name))
    return found


def _datasets_schemas(database: DatabaseInfo, catalog: Optional[str]) -> list[str]:
    return sorted(_datasets(database, catalog))


def _datasets_tables(database: DatabaseInfo, catalog: Optional[str], schemas: list[str]) -> Tables:
    return {schema: [(name, "table") for name in sorted(names)] for schema, names in _datasets(database, catalog).items()}


# --- named -------------------------------------------------------------------------------------


def _named_schemas(_database: DatabaseInfo, _catalog: Optional[str]) -> list[str]:
    named = settings.NLSQL_INTERROGATE_SCHEMAS.value()
    if not named:
        raise NotAvailable("NLSQL_INTERROGATE_SCHEMAS names no schemas.")
    return [str(name) for name in named]


SOURCES: dict[str, _Source] = {
    "inspector": _Source("Superset lists", _inspector_schemas, _none),
    "catalog": _Source("The catalog lists", _catalog_schemas, _catalog_tables),
    "dictionary": _Source("The data dictionary names", _dictionary_schemas, _dictionary_tables),
    "datasets": _Source("Superset's datasets name", _datasets_schemas, _datasets_tables),
    "named": _Source("NLSQL_INTERROGATE_SCHEMAS names", _named_schemas, _none),
}
