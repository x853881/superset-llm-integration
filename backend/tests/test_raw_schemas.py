"""Raw copies of curated schemas (FOO_RAW beside FOO) aren't read."""

from unittest.mock import patch

from flask import Flask

from streams import final_stage
from test_db_interrogation import FakeModel, _interrogate
from waxwing.nltosqlandback import raw_schemas, schema_sources
from waxwing.nltosqlandback.superset_db import DatabaseInfo


def _hidden(*schemas, **config):
    app = Flask(__name__)
    app.config.update(config)
    with app.app_context():
        return raw_schemas.hidden(schemas)


def test_a_raw_schema_is_hidden_when_its_curated_schema_is_there():
    assert _hidden("FOO", "FOO_RAW", "BAR") == {"FOO_RAW"}


def test_a_raw_schema_with_no_curated_schema_stays():
    assert _hidden("BAR_RAW", "FOO") == set()


def test_names_are_matched_ignoring_case():
    assert _hidden("foo", "FOO_raw") == {"FOO_raw"}


def test_a_schema_named_only_the_suffix_stays():
    assert _hidden("_RAW", "") == set()


def test_the_suffix_can_be_set():
    assert _hidden("FOO", "FOO_RAW", "FOO_STG", NLSQL_RAW_SCHEMA_SUFFIX="_STG") == {"FOO_STG"}


def test_a_blank_suffix_hides_nothing(monkeypatch):
    assert _hidden("FOO", "FOO_RAW", NLSQL_RAW_SCHEMA_SUFFIX="") == set()
    assert _hidden("FOO", "FOO_RAW", NLSQL_RAW_SCHEMA_SUFFIX="  ") == set()
    monkeypatch.setenv("NLSQL_RAW_SCHEMA_SUFFIX", "")
    assert _hidden("FOO", "FOO_RAW", NLSQL_RAW_SCHEMA_SUFFIX="_RAW") == set()


def test_a_raw_schema_named_in_the_schemas_to_read_stays():
    assert _hidden("FOO", "FOO_RAW", NLSQL_INTERROGATE_SCHEMAS=["foo", "foo_raw"]) == set()


class _Paired(FakeModel):
    def get_all_schema_names(self, catalog=None, force=False):
        return {"public", "public_raw", "archive_raw", "information_schema"}


def _find(**config):
    app = Flask(__name__)
    app.config.update(config)
    with app.app_context():
        return schema_sources.find(DatabaseInfo(id=7, name="examples", backend="postgres", dialect="postgres", model=_Paired()), None)


def test_a_read_passes_over_raw_copies_and_counts_them(caplog):
    caplog.set_level("INFO", logger="waxwing.nltosqlandback.schema_sources")
    found = _find()
    assert (found.schemas, found.skipped, found.raw) == (["archive_raw", "public"], 1, 1)
    assert "found raw copies, not read: ['public_raw']" in caplog.text


def test_a_read_reads_every_schema_when_the_suffix_is_blank():
    found = _find(NLSQL_RAW_SCHEMA_SUFFIX="")
    assert (found.schemas, found.raw) == (["archive_raw", "public", "public_raw"], 0)


def test_a_read_says_how_many_raw_copies_it_left_out(monkeypatch, caplog):
    caplog.set_level("INFO", logger="waxwing.nltosqlandback.db_interrogation")
    found = schema_sources.Found(source="datasets", schemas=["public"], tables={"public": [("orders", "table")]}, raw=1)
    with patch.object(schema_sources, "find", return_value=found):
        _result, events, _llm, _model = _interrogate(monkeypatch)
    assert final_stage(events, "schemas")["detail"] == "1 schema (1 raw left out), from datasets"
    assert "1 schemas from datasets (1 raw left out), 1 tables" in caplog.text
