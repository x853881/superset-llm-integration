import sys
import types
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from waxwing.nltosqlandback import superset_db
from waxwing.nltosqlandback.nlsql_backend import schema_enabled
from waxwing.nltosqlandback.superset_db import DatabaseInfo

EXAMPLES_UUID = "a2dc77af-e654-49bb-b321-40f6b559a1ee"


def _database(name: str, uuid=None) -> DatabaseInfo:
    return DatabaseInfo(id=1, name=name, backend="sqlite", dialect="sqlite", model=SimpleNamespace(uuid=uuid))


@pytest.fixture
def superset_constants(monkeypatch):
    monkeypatch.setitem(sys.modules, "superset", types.ModuleType("superset"))
    monkeypatch.setitem(sys.modules, "superset.constants", SimpleNamespace(EXAMPLES_DB_UUID=EXAMPLES_UUID))


def test_the_examples_database_is_known_by_superset_s_uuid(superset_constants):
    assert superset_db.is_examples_database(_database("My examples", EXAMPLES_UUID))
    assert not superset_db.is_examples_database(_database("examples", "11111111-2222-3333-4444-555555555555"))


def test_without_superset_s_uuid_it_is_known_by_name():
    assert superset_db.is_examples_database(_database("examples"))
    assert not superset_db.is_examples_database(_database("Warehouse"))


@pytest.mark.parametrize("enabled, database, expected", [
    ("true", _database("examples"), True),
    ("true", _database("Estate Oracle"), False),
    ("true", None, False),
    ("false", _database("examples"), False),
])
def test_the_semantic_schema_is_only_for_the_examples_database(monkeypatch, enabled, database, expected):
    monkeypatch.setenv("NLSQL_SEMANTIC_SCHEMA_ENABLED", enabled)
    with patch("waxwing.nltosqlandback.sql_checks.current_database", return_value=database):
        assert schema_enabled() is expected
