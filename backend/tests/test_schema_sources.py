"""Where a database read gets its list of schemas: the sources ``NLSQL_SCHEMA_SOURCE`` names, tried
in order, and what every source found when none finds one."""

from unittest.mock import patch

from flask import Flask

from streams import final_stage
from test_db_interrogation import FakeModel, _interrogate
from waxwing.nltosqlandback import bulk_structure, data_dictionary, schema_sources
from waxwing.nltosqlandback.superset_db import DatabaseInfo


class _Empty(FakeModel):
    def get_all_schema_names(self, catalog=None, force=False):
        return set()


def _database(model=None, dialect="postgres"):
    return DatabaseInfo(id=7, name="examples", backend=dialect, dialect=dialect, model=model or _Empty())


def _find(database, **config):
    app = Flask(__name__)
    app.config.update(config)
    with app.app_context():
        return schema_sources.find(database, None)


def _catalog(rows_for):
    """A stand-in for running catalog queries: `rows_for(sql)` gives the rows."""
    return patch.object(bulk_structure, "superset_runner", lambda _database, _catalog: lambda sql: (rows_for(sql), False))


def test_the_default_order_starts_with_superset_s_own_listing():
    assert schema_sources.order() == ["inspector", "catalog", "dictionary", "datasets"]


def test_the_order_comes_from_the_environment_and_leaves_out_unknown_names(monkeypatch, caplog):
    monkeypatch.setenv("NLSQL_SCHEMA_SOURCE", "Catalog, nonsense, datasets, catalog")
    assert schema_sources.order() == ["catalog", "datasets"]
    assert "nonsense" in caplog.text


def test_the_order_can_be_one_name_in_the_config():
    app = Flask(__name__)
    app.config["NLSQL_SCHEMA_SOURCE"] = "named"
    with app.app_context():
        assert schema_sources.order() == ["named"]


def test_superset_s_listing_is_used_when_it_finds_schemas():
    found = _find(_database(FakeModel()))
    assert (found.source, found.schemas, found.skipped, found.tables) == ("inspector", ["archive", "public"], 1, {})


def test_the_next_source_is_tried_when_one_finds_none():
    found = _find(_database(), NLSQL_SCHEMA_SOURCE=["inspector", "named"], NLSQL_INTERROGATE_SCHEMAS=["sales"])
    assert (found.source, found.schemas, found.tables) == ("named", ["sales"], {})


def test_the_next_source_is_tried_when_one_fails():
    class Broken(FakeModel):
        def get_all_schema_names(self, catalog=None, force=False):
            raise RuntimeError("ORA-01017")

    found = _find(_database(Broken()), NLSQL_SCHEMA_SOURCE=["inspector", "named"], NLSQL_INTERROGATE_SCHEMAS=["sales"])
    assert found.source == "named"


def test_the_catalog_lists_oracle_s_schemas_and_their_tables_in_superset_s_spelling():
    def rows(sql):
        if "DISTINCT owner" in sql:
            return [("HR",), ("SYS",), ("MixedCase",)]
        assert "'HR'" in sql and "'MixedCase'" in sql and "'SYS'" not in sql
        return [("HR", "EMPLOYEES", "table"), ("HR", "EMP_V", "view"), ("MixedCase", "Things", "table")]

    with _catalog(rows):
        found = _find(_database(dialect="oracle"), NLSQL_SCHEMA_SOURCE="catalog")
    assert found.source == "catalog"
    assert found.schemas == ["MixedCase", "hr"]
    assert found.skipped == 1
    assert found.tables == {"hr": [("emp_v", "view"), ("employees", "table")], "MixedCase": [("Things", "table")]}


def test_the_catalog_lists_trino_s_schemas_from_information_schema():
    def rows(sql):
        if "schemata" in sql:
            assert '"lake".information_schema.schemata' in sql
            return [("sales",), ("information_schema",)]
        return [("sales", "orders", "table"), ("sales", "order_view", "view")]

    with _catalog(rows):
        app = Flask(__name__)
        app.config["NLSQL_SCHEMA_SOURCE"] = "catalog"
        with app.app_context():
            found = schema_sources.find(_database(dialect="trino"), "lake")
    assert (found.schemas, found.tables) == (["sales"], {"sales": [("order_view", "view"), ("orders", "table")]})


def test_tables_too_many_to_list_from_the_catalog_are_left_to_superset():
    def rows(sql):
        if "DISTINCT owner" in sql:
            return [("HR",)]
        raise bulk_structure.TooManyRows("all_tables")

    with _catalog(rows):
        found = _find(_database(dialect="oracle"), NLSQL_SCHEMA_SOURCE="catalog")
    assert (found.source, found.schemas, found.tables) == ("catalog", ["hr"], {})


def test_the_dictionary_gives_the_schemas_and_tables_it_describes():
    dictionary = data_dictionary.from_rows("dd", [
        ("sales", None, None, "Sales"),
        ("hr", "staff", None, "People"),
        ("hr", "pay", "amount", "Gross"),
    ])
    with patch.object(data_dictionary, "configured", return_value=object()), \
            patch.object(data_dictionary, "read", return_value=(dictionary, [])):
        found = _find(_database(), NLSQL_SCHEMA_SOURCE="dictionary")
    assert found.schemas == ["hr", "sales"]
    assert found.tables == {"hr": [("pay", "table"), ("staff", "table")]}


def test_with_no_source_finding_a_schema_every_source_says_what_it_found_without_naming_schemas(caplog):
    model = FakeModel()
    found = _find(_database(model), NLSQL_SCHEMA_SOURCE=["inspector", "catalog"], NLSQL_INTERROGATE_SCHEMAS=["nowhere"])
    assert found.source is None and found.schemas == []
    assert found.why.startswith("inspector: Superset lists 3 schemas, and NLSQL_INTERROGATE_SCHEMAS names none")
    assert "catalog: there are no catalog queries for postgres." in found.why
    assert "Not tried: dictionary: there's no data dictionary" in found.why
    assert "Not tried: datasets: Superset's datasets can't be read here." in found.why
    assert "Not tried: named: found 1 schema to read." in found.why
    assert "(now inspector, catalog)" in found.why
    assert "public" not in found.why and "archive" not in found.why
    assert "tried inspector, catalog): inspector: Superset lists 3 schemas" in caplog.text


def test_a_read_uses_the_tables_its_source_listed_and_says_where_they_came_from(monkeypatch, caplog):
    caplog.set_level("INFO", logger="waxwing.nltosqlandback.db_interrogation")
    found = schema_sources.Found(source="datasets", schemas=["public"], tables={"public": [("orders", "table")]})
    with patch.object(schema_sources, "find", return_value=found):
        result, events, _llm, model = _interrogate(monkeypatch)
    assert result["schemaCount"] == 1 and result["tableCount"] == 1
    assert ("public", True) not in model.forced
    assert final_stage(events, "schemas")["detail"] == "1 schema, from datasets"
    assert "read of examples (read in full): 1 schemas from datasets, 1 tables, 0 views, 0 problems" in caplog.text


def test_superset_s_listing_still_lists_the_tables_a_source_left_out(monkeypatch):
    found = schema_sources.Found(source="named", schemas=["public"], tables={})
    with patch.object(schema_sources, "find", return_value=found):
        result, _events, _llm, model = _interrogate(monkeypatch)
    assert ("public", True) in model.forced and result["tableCount"] == 2
