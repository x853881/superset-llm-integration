import re
from pathlib import Path

import pytest
from flask import Flask

from waxwing.nltosqlandback import settings
from waxwing.nltosqlandback.llm_provider import provider_routing, temperature, thinking

SOURCE = Path(__file__).resolve().parent.parent / "src" / "waxwing" / "nltosqlandback"
README = Path(__file__).resolve().parent.parent.parent / "README.md"
OPENROUTER = "https://openrouter.ai/api/v1"


@pytest.fixture
def app():
    app = Flask(__name__)
    with app.app_context():
        yield app


def test_the_environment_comes_before_the_config_and_the_config_before_the_default(app, monkeypatch):
    assert settings.NLSQL_LLM_MODEL.value() == "gemma3:4b"
    app.config["NLSQL_LLM_MODEL"] = "config-model"
    assert settings.NLSQL_LLM_MODEL.value() == "config-model"
    monkeypatch.setenv("NLSQL_LLM_MODEL", "env-model")
    assert settings.NLSQL_LLM_MODEL.value() == "env-model"


def test_a_config_value_is_used_as_it_is(app):
    app.config["NLSQL_LLM_LOG_FILE"] = None
    app.config["NLSQL_SCHEMA_TOP_K"] = "12"
    assert settings.NLSQL_LLM_LOG_FILE.value() is None
    assert settings.NLSQL_SCHEMA_TOP_K.value() == "12"


def test_outside_an_app_the_environment_and_default_still_count(monkeypatch):
    assert settings.NLSQL_SCHEMA_TOP_K.value() == 8
    monkeypatch.setenv("NLSQL_SCHEMA_TOP_K", "12")
    assert settings.NLSQL_SCHEMA_TOP_K.value() == 12


@pytest.mark.parametrize("text, value", [("true", True), ("Yes", True), ("on", True), ("1", True),
                                         ("false", False), ("NO", False), ("off", False), ("0", False)])
def test_true_or_false_from_the_environment(app, monkeypatch, text, value):
    monkeypatch.setenv("NLSQL_MARK_TERMS", text)
    assert settings.NLSQL_MARK_TERMS.value() is value


def test_numbers_lists_and_dicts_from_the_environment(app, monkeypatch):
    monkeypatch.setenv("NLSQL_LLM_TIMEOUT_SECONDS", "90")
    monkeypatch.setenv("NLSQL_LLM_TOP_P", "0.9")
    monkeypatch.setenv("NLSQL_INTERROGATE_SCHEMAS", " HR, FINANCE ,")
    monkeypatch.setenv("NLSQL_INTERROGATE_EXCLUDE_SCHEMAS", '["SYS", "AUDIT"]')
    monkeypatch.setenv("NLSQL_PHOENIX_HEADERS", '{"X-Team": "data"}')
    assert settings.NLSQL_LLM_TIMEOUT_SECONDS.value() == 90
    assert settings.NLSQL_LLM_TOP_P.value() == 0.9
    assert settings.NLSQL_INTERROGATE_SCHEMAS.value() == ["HR", "FINANCE"]
    assert settings.NLSQL_INTERROGATE_EXCLUDE_SCHEMAS.value() == ["SYS", "AUDIT"]
    assert settings.NLSQL_PHOENIX_HEADERS.value() == {"X-Team": "data"}


def test_an_empty_variable_is_unset_unless_the_setting_is_text(app, monkeypatch):
    app.config["NLSQL_SCHEMA_TOP_K"] = 5
    monkeypatch.setenv("NLSQL_SCHEMA_TOP_K", "")
    app.config["NLSQL_LLM_USER_HEADER"] = "X-User"
    monkeypatch.setenv("NLSQL_LLM_USER_HEADER", "")
    monkeypatch.setenv("NLSQL_PHOENIX_ENDPOINT", " ")
    assert settings.NLSQL_SCHEMA_TOP_K.value() == 5
    assert settings.NLSQL_LLM_USER_HEADER.value() == ""
    assert settings.NLSQL_PHOENIX_ENDPOINT.value() is None


def test_a_value_that_isnt_its_type_names_the_setting_but_not_the_value(app, monkeypatch):
    monkeypatch.setenv("NLSQL_LLM_REQUEST_USAGE", "secret-ish")
    with pytest.raises(ValueError) as raised:
        settings.NLSQL_LLM_REQUEST_USAGE.value()
    assert "NLSQL_LLM_REQUEST_USAGE" in str(raised.value) and "true or false" in str(raised.value)
    assert "secret-ish" not in str(raised.value)
    monkeypatch.setenv("NLSQL_PHOENIX_HEADERS", "[1, 2]")
    with pytest.raises(ValueError, match="a JSON object"):
        settings.NLSQL_PHOENIX_HEADERS.value()


def test_is_set_tells_unset_from_set_to_none(app, monkeypatch):
    assert not settings.NLSQL_LLM_TEMPERATURE.is_set()
    app.config["NLSQL_LLM_TEMPERATURE"] = None
    assert settings.NLSQL_LLM_TEMPERATURE.is_set()
    del app.config["NLSQL_LLM_TEMPERATURE"]
    monkeypatch.setenv("NLSQL_LLM_TEMPERATURE", " ")
    assert not settings.NLSQL_LLM_TEMPERATURE.is_set()
    monkeypatch.setenv("NLSQL_LLM_TEMPERATURE", "0.2")
    assert settings.NLSQL_LLM_TEMPERATURE.is_set()


def test_sampling_and_routing_from_the_environment(app, monkeypatch):
    monkeypatch.setenv("NLSQL_LLM_TEMPERATURE", "0.2")
    monkeypatch.setenv("NLSQL_LLM_THINKING", "off")
    monkeypatch.setenv("NLSQL_LLM_PROVIDER_ROUTING", "{}")
    assert temperature(OPENROUTER) == 0.2
    assert thinking() is False
    assert provider_routing(OPENROUTER) is None


def test_each_setting_is_declared_under_its_own_name():
    declared = {attribute: value for attribute, value in vars(settings).items() if isinstance(value, settings.Setting)}
    assert all(attribute == setting.name for attribute, setting in declared.items())
    assert set(declared) == settings.KNOWN
    assert settings.named("NLSQL_LLM_CLIENT_CERT") is settings.NLSQL_LLM_CLIENT_CERT


def test_every_setting_the_code_names_is_known_and_in_the_readme():
    named = set()
    for path in SOURCE.glob("*.py"):
        named.update(re.findall(r'"(NLSQL_[A-Z0-9_]+)"', path.read_text(encoding="utf-8")))
        named.update(re.findall(r"settings\.(NLSQL_[A-Z0-9_]+)\b", path.read_text(encoding="utf-8")))
    prefixes = {"NLSQL_LLM", "NLSQL_EMBEDDING"}
    assert named - prefixes - settings.KNOWN - set(settings.REPLACED) == set()
    readme = README.read_text(encoding="utf-8")
    assert {name for name in settings.KNOWN if name not in readme} == set()


def test_unknown_names_are_reported(app, monkeypatch):
    app.config["NLSQL_SCHEMA_TOPK"] = 4
    monkeypatch.setenv("NLSQL_LLM_MODLE", "m")
    monkeypatch.setenv("NLSQL_LLM_MODEL", "m")
    assert settings.unknown() == ["NLSQL_LLM_MODLE", "NLSQL_SCHEMA_TOPK"]


def test_replaced_names_are_reported_with_their_replacement_not_as_unknown(app, monkeypatch):
    app.config["NLSQL_EMBEDDING_MODEL"] = "m"
    monkeypatch.setenv("NLSQL_EMBEDDING_QUERY_PREFIX", "")
    assert settings.replaced() == ["NLSQL_EMBEDDING_MODEL (by NLSQL_EMBEDDING)", "NLSQL_EMBEDDING_QUERY_PREFIX (by NLSQL_EMBEDDING)"]
    assert settings.unknown() == []


def test_settings_set_in_both_places_to_different_values_are_named(app, monkeypatch):
    app.config["NLSQL_LLM_MODEL"] = "same"
    app.config["NLSQL_SEMANTIC_SCHEMA_ENABLED"] = False
    app.config["NLSQL_INTERROGATE_SCHEMAS"] = ("HR", "FINANCE")
    app.config["NLSQL_SCHEMA_TOP_K"] = 8
    monkeypatch.setenv("NLSQL_LLM_MODEL", "same")
    monkeypatch.setenv("NLSQL_SEMANTIC_SCHEMA_ENABLED", "true")
    monkeypatch.setenv("NLSQL_INTERROGATE_SCHEMAS", "HR,FINANCE")
    monkeypatch.setenv("NLSQL_SCHEMA_TOP_K", "eight")
    monkeypatch.setenv("NLSQL_MARK_TERMS", "true")
    assert settings.differing() == ["NLSQL_SCHEMA_TOP_K", "NLSQL_SEMANTIC_SCHEMA_ENABLED"]


def test_a_text_or_dict_setting_is_read_as_json_when_it_starts_with_a_brace(app, monkeypatch):
    monkeypatch.setenv("NLSQL_STRUCTURE_READ", "per_schema")
    assert settings.NLSQL_STRUCTURE_READ.value() == "per_schema"
    monkeypatch.setenv("NLSQL_STRUCTURE_READ", '{"Estate Oracle": "per_database", "default": "per_schema"}')
    assert settings.NLSQL_STRUCTURE_READ.value() == {"Estate Oracle": "per_database", "default": "per_schema"}


def test_embedding_is_one_model_for_both_sides_with_a_prefix_for_either(app):
    app.config["NLSQL_EMBEDDING"] = {"model": "qwen", "query": {"prefix": "Query: "}}
    assert settings.NLSQL_EMBEDDING.value() == settings.EmbeddingSides(
        document=settings.EmbeddingSide("qwen"), query=settings.EmbeddingSide("qwen", "Query: ")
    )


def test_embedding_can_have_a_model_for_each_side_from_the_environment(app, monkeypatch):
    monkeypatch.setenv("NLSQL_EMBEDDING", '{"document": {"model": "v4-doc"}, "query": {"model": "v4-query"}}')
    sides = settings.NLSQL_EMBEDDING.value()
    assert (sides.document.model, sides.query.model, sides.document.prefix, sides.query.prefix) == ("v4-doc", "v4-query", "", "")


def test_embedding_can_add_fields_to_each_side_s_requests(app):
    app.config["NLSQL_EMBEDDING"] = {
        "model": "cohere-embed-v4-text",
        "document": {"extra": {"input_type": "search_document"}},
        "query": {"extra": {"input_type": "search_query"}},
    }
    sides = settings.NLSQL_EMBEDDING.value()
    assert sides.document == settings.EmbeddingSide("cohere-embed-v4-text", "", {"input_type": "search_document"})
    assert sides.query == settings.EmbeddingSide("cohere-embed-v4-text", "", {"input_type": "search_query"})


def test_embedding_s_default_is_nomic_with_its_prefixes(app):
    sides = settings.NLSQL_EMBEDDING.value()
    assert sides.document == settings.EmbeddingSide("nomic-embed-text", "search_document: ")
    assert sides.query == settings.EmbeddingSide("nomic-embed-text", "search_query: ")


@pytest.mark.parametrize("value, says", [
    # A model at the top and on a side, as when switching from one form to the other.
    ({"model": "m", "query": {"model": "q"}}, "at the top and for a side"),
    ({"model": "m", "document": {"model": "d"}, "query": {"model": "q"}}, "at the top and for a side"),
    # A model on one side only, as when adding a query alias and forgetting the document one.
    ({"document": {"model": "d"}}, "not the query side"),
    ({"query": {"model": "q"}, "document": {"prefix": "p"}}, "not the document side"),
    # The same model named for both sides, as when an alias is pasted twice.
    ({"document": {"model": "m"}, "query": {"model": "m"}}, "same model for both sides"),
    ({"document": {"model": "m", "prefix": "d: "}, "query": {"model": "m", "prefix": "q: "}}, "same model for both sides"),
    # No model at all.
    ({}, "names no model"),
    ({"query": {"prefix": "p"}}, "names no model"),
    ({"model": ""}, "names no model"),
    # A prefix meant for both sides, put at the top.
    ({"model": "m", "prefix": "p"}, 'a prefix goes inside "document" or "query"'),
    # The old flat names, or a typo, as keys.
    ({"model": "m", "query_prefix": "p"}, "keys it doesn't know (query_prefix)"),
    ({"Model": "m"}, "keys it doesn't know (Model)"),
    ({"model": "m", "documents": {}}, "keys it doesn't know (documents)"),
    ({"model": "m", "query": {"prefx": "p"}}, "query has keys it doesn't know (prefx)"),
    # A side written as its prefix or its model, not an object.
    ({"model": "m", "query": "q"}, "query should be an object"),
    ({"model": "m", "document": None}, "document should be an object"),
    # Not text.
    ({"model": 3}, "model should be text"),
    ({"model": "m", "query": {"prefix": ["p"]}}, "query prefix should be text"),
    ({"model": "m", "query": {"extra": "search_query"}}, "query extra should be an object"),
    ({"model": "m", "document": {"extra": {"model": "secret-ish"}}}, "document extra can't set \"model\" or \"input\""),
    ({"document": {"model": "c"}, "query": {"model": "c", "extra": {"input_type": "q"}}}, "with a \"prefix\" or \"extra\" per side"),
    # A model's name on its own, as NLSQL_EMBEDDING_MODEL was.
    ("secret-ish-model", 'should be {"model": ...}'),
])
def test_embedding_in_the_wrong_shape_says_what_s_wrong_but_not_the_values(app, value, says):
    app.config["NLSQL_EMBEDDING"] = value
    with pytest.raises(ValueError) as raised:
        settings.NLSQL_EMBEDDING.value()
    assert says in str(raised.value) and str(raised.value).startswith("NLSQL_EMBEDDING")
    assert "secret-ish" not in str(raised.value)


def test_a_replaced_setting_still_set_is_an_error_naming_its_replacement(app, monkeypatch):
    app.config["NLSQL_EMBEDDING"] = {"model": "m"}
    monkeypatch.setenv("NLSQL_EMBEDDING_QUERY_PREFIX", "")
    with pytest.raises(ValueError, match="NLSQL_EMBEDDING_QUERY_PREFIX is set, but replaced by NLSQL_EMBEDDING"):
        settings.NLSQL_EMBEDDING.value()
    assert settings.REPLACED["NLSQL_EMBEDDING_MODEL"] == "NLSQL_EMBEDDING"


# A model's name on its own, and a prefix with a real line break in it (from a shell, say), which JSON doesn't allow.
@pytest.mark.parametrize("raw", ["secret-ish-model", '{"model": "secret-ish", "query": {"prefix": "a\nb"}}'])
def test_embedding_in_the_environment_that_isnt_json_says_so_but_not_the_value(app, monkeypatch, raw):
    monkeypatch.setenv("NLSQL_EMBEDDING", raw)
    with pytest.raises(ValueError) as raised:
        settings.NLSQL_EMBEDDING.value()
    assert "NLSQL_EMBEDDING in the environment isn't a JSON object" in str(raised.value)
    assert "secret-ish" not in str(raised.value)
