from flask import Flask

from waxwing.nltosqlandback import settings_report


def _summary(**config):
    app = Flask(__name__)
    app.config.update(config)
    with app.app_context():
        return settings_report.summary()


def test_names_hosts_and_models_but_never_the_key():
    text = _summary(
        NLSQL_LLM_BASE_URL="https://models.example.com/v1",
        NLSQL_LLM_MODEL="site-model",
        NLSQL_LLM_API_KEY="secret-value",
        NLSQL_EMBEDDING_BASE_URL="https://embed.example.com/v1",
        NLSQL_EMBEDDING={"model": "site-embedder"},
    )
    assert "model site-model at models.example.com, key set" in text
    assert "embeddings site-embedder at embed.example.com" in text
    assert "secret-value" not in text


def test_names_each_side_s_model_when_they_differ():
    text = _summary(NLSQL_EMBEDDING={"document": {"model": "embed-doc"}, "query": {"model": "embed-query"}})
    assert "embeddings embed-doc for tables, embed-query for requests, at host.docker.internal" in text


def test_names_a_replaced_setting_that_is_still_set():
    text = _summary(NLSQL_EMBEDDING_MODEL="site-embedder")
    assert "embeddings unreadable (ValueError: NLSQL_EMBEDDING_MODEL is set, but replaced by NLSQL_EMBEDDING)" in text
    assert "replaced settings, still set: NLSQL_EMBEDDING_MODEL (by NLSQL_EMBEDDING)" in text
    assert "unknown settings" not in text


def test_shows_the_site_choices():
    text = _summary(
        NLSQL_STRUCTURE_READ="per_schema",
        NLSQL_SCHEMA_EMBEDDINGS=True,
        NLSQL_DATA_DICTIONARY={"schemas": {"table": "dataset_library.datasets",
                                           "columns": {"schema": "name", "description": "description"}}},
        NLSQL_TABLE_SELECTION_ALLOWED=["embedding", "embedding-then-model"],
    )
    assert "structure read per_schema" in text
    assert "table embeddings on" in text
    assert "dictionary dataset_library.datasets" in text
    assert "table selection embedding, allowed embedding, embedding-then-model" in text


def test_says_raw_schemas_are_read_when_the_suffix_is_blank():
    assert "raw schemas read" in _summary(NLSQL_RAW_SCHEMA_SUFFIX="")


def test_the_defaults_when_nothing_is_set():
    text = _summary()
    assert "key not set" in text
    assert "database info on" in text
    assert "structure read per_table" in text
    assert "raw schemas skipped (_RAW)" in text
    assert "table embeddings off" in text
    assert "dictionary none" in text


def test_a_setting_that_cannot_be_read_is_reported_not_raised():
    text = _summary(NLSQL_TABLE_SELECTION_ALLOWED=5)
    assert "table selection unreadable (TypeError" in text
    assert "database info on" in text


def test_names_the_settings_from_the_environment_and_what_they_override(monkeypatch):
    monkeypatch.setenv("NLSQL_LLM_MODEL", "env-model")
    monkeypatch.setenv("NLSQL_SCHEMA_EMBEDDINGS", "true")
    text = _summary(NLSQL_LLM_MODEL="config-model")
    assert "model env-model" in text
    assert "table embeddings on" in text
    assert ("from the environment NLSQL_LLM_MODEL, NLSQL_SCHEMA_EMBEDDINGS "
            "(over config: NLSQL_LLM_MODEL; different from config: NLSQL_LLM_MODEL)") in text


def test_an_override_with_the_same_value_isnt_called_different(monkeypatch):
    monkeypatch.setenv("NLSQL_LLM_MODEL", "same-model")
    text = _summary(NLSQL_LLM_MODEL="same-model")
    assert "from the environment NLSQL_LLM_MODEL (over config: NLSQL_LLM_MODEL)" in text


def test_names_a_setting_it_does_not_know(monkeypatch):
    monkeypatch.setenv("NLSQL_SCHEMA_EMBEDINGS", "true")
    text = _summary(NLSQL_STRUCTUR_READ="per_schema")
    assert "unknown settings, ignored: NLSQL_SCHEMA_EMBEDINGS, NLSQL_STRUCTUR_READ" in text
    assert "from the environment NLSQL_SCHEMA_EMBEDINGS" in text
