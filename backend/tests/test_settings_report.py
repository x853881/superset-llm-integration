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


def test_says_which_sides_have_a_prefix_or_extra_fields_but_not_their_values():
    text = _summary(NLSQL_EMBEDDING={
        "model": "cohere", "document": {"extra": {"input_type": "search_document"}}, "query": {"prefix": "q: ", "extra": {"input_type": "search_query"}},
    })
    assert "embeddings cohere (tables extra input_type; requests a prefix and extra input_type) at host.docker.internal" in text
    assert "search_query" not in text and "q: " not in text


def test_names_a_replaced_setting_that_is_still_set():
    text = _summary(NLSQL_EMBEDDING_MODEL="site-embedder")
    assert "embeddings unreadable (ValueError: NLSQL_EMBEDDING_MODEL is set, but replaced by NLSQL_EMBEDDING)" in text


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
    assert "model gemma3:4b at host.docker.internal, key not set" in text
    assert "embeddings nomic-embed-text (tables a prefix; requests a prefix) at host.docker.internal" in text
    assert "database info on" in text
    assert "structure read per_table" in text
    assert "raw schemas skipped (_RAW)" in text
    assert "table embeddings off" in text
    assert "dictionary none" in text
    assert "from the environment none" in text


def test_shows_how_the_structure_and_dictionary_are_read():
    text = _summary(
        NLSQL_STRUCTURE_READ="per_schema",
        NLSQL_DATA_DICTIONARY={"schemas": {"table": "dataset_library.datasets",
                                           "columns": {"schema": "name", "description": "description"}}},
    )
    assert "structure read per_schema" in text
    assert "dictionary dataset_library.datasets" in text


def test_says_when_database_info_is_off():
    assert "database info off" in _summary(NLSQL_DB_INFO=False)


def test_a_setting_that_cannot_be_read_is_reported_not_raised(monkeypatch):
    monkeypatch.setenv("NLSQL_LLM_THINKING", "maybe")
    text = _summary()
    assert "model unreadable (ValueError: NLSQL_LLM_THINKING in the environment isn't true or false)" in text
    assert "embeddings nomic-embed-text" in text


def test_names_the_settings_from_the_environment_and_what_they_override(monkeypatch):
    monkeypatch.setenv("NLSQL_LLM_MODEL", "env-model")
    monkeypatch.setenv("NLSQL_MARK_TERMS", "false")
    text = _summary(NLSQL_LLM_MODEL="config-model")
    assert "model env-model" in text
    assert ("from the environment NLSQL_LLM_MODEL, NLSQL_MARK_TERMS "
            "(over config: NLSQL_LLM_MODEL; different from config: NLSQL_LLM_MODEL)") in text


def test_an_override_with_the_same_value_isnt_called_different(monkeypatch):
    monkeypatch.setenv("NLSQL_LLM_MODEL", "same-model")
    text = _summary(NLSQL_LLM_MODEL="same-model")
    assert "from the environment NLSQL_LLM_MODEL (over config: NLSQL_LLM_MODEL)" in text
