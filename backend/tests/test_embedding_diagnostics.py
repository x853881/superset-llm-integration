"""What an embedding call is logged with: where it went, its headers, certificates, trust, proxy, and
the same call as curl - never a key."""

from unittest.mock import MagicMock, patch

import pytest
import requests

from waxwing.nltosqlandback import embedding_client, embedding_diagnostics
from waxwing.nltosqlandback.embedding_provider import EmbeddingProvider
from waxwing.nltosqlandback.tls import TlsSettings

URL = "https://models.example/v1/embeddings"
BODY = {"input_type": "search_query", "model": "cohere", "input": "a long request about orders"}


@pytest.fixture(autouse=True)
def _no_proxy_or_ca_variables(monkeypatch):
    for name in embedding_diagnostics._PROXY_VARIABLES + embedding_diagnostics._CA_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    embedding_diagnostics._logged.clear()


def test_the_curl_command_leaves_the_key_out_and_shortens_the_input():
    provider = EmbeddingProvider(model="cohere", base_url="https://models.example/v1", api_key="sk-secret", user_header="X-User")
    command = embedding_diagnostics.curl(provider, URL, {"X-User": "ann", "Authorization": "Bearer sk-secret"}, BODY, None)
    assert "sk-secret" not in command
    assert '-H "Authorization: Bearer $NLSQL_EMBEDDING_API_KEY"' in command
    assert "-H 'X-User: ann'" in command
    assert """--data '{"input_type": "search_query", "model": "cohere", "input": "test"}'""" in command
    assert "--noproxy '*'" in command
    assert "--cacert" not in embedding_diagnostics.curl(provider, "http://embed/v1/embeddings", {}, BODY, None)


def test_with_nothing_set_the_call_trusts_requests_bundle_and_curl_is_told_so():
    provider = EmbeddingProvider(model="cohere", base_url="https://models.example/v1")
    bundle = requests.utils.DEFAULT_CA_BUNDLE_PATH
    assert f"--cacert {bundle}" in embedding_diagnostics.curl(provider, URL, {}, BODY, None)
    text = embedding_diagnostics.describe(provider, URL, {}, BODY)
    assert f"trusts: requests' bundle only, {bundle}" in text and "Not the system's store" in text
    assert "this trusts requests' bundle; the LLM calls trust the system store" in text


def test_a_ca_bundle_and_client_certificate_go_into_curl():
    provider = EmbeddingProvider(
        model="cohere", base_url="https://models.example/v1",
        tls=TlsSettings(client_cert="/certs/client.pem", key_password="pw", ca_bundle="/certs/ca.pem"),
    )
    command = embedding_diagnostics.curl(provider, URL, {}, BODY, None)
    assert "--cacert /certs/ca.pem --cert /certs/client.pem" in command
    assert '--pass "$KEY_PASSWORD"' in command and "pw " not in command


def test_a_proxy_from_the_environment_is_named_without_its_password(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://user:hunter2@proxy.example:3128")
    provider = EmbeddingProvider(model="cohere", base_url="https://models.example/v1")
    text = embedding_diagnostics.describe(provider, URL, {}, BODY)
    assert "hunter2" not in text
    assert "proxy: http://proxy.example:3128, from the environment" in text
    assert "--proxy http://proxy.example:3128" in text
    assert "this goes through the proxy; the LLM calls never use one" in text


def test_no_proxy_covering_the_host_means_no_proxy(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:3128")
    monkeypatch.setenv("NO_PROXY", "models.example")
    text = embedding_diagnostics.describe(EmbeddingProvider(model="cohere", base_url="https://models.example/v1"), URL, {}, BODY)
    assert "proxy: none (NO_PROXY covers it: models.example)" in text


def test_each_setup_is_logged_once_and_every_failure_is_logged(caplog):
    provider = EmbeddingProvider(model="cohere", base_url="http://embed/v1")
    ok = MagicMock()
    ok.json.return_value = {"data": [{"embedding": [0.1]}], "usage": {}}
    refused = MagicMock(status_code=403, text='{"error": "not allowed"}')
    refused.raise_for_status.side_effect = requests.exceptions.HTTPError("403 Client Error: Forbidden")
    with caplog.at_level("INFO", logger=embedding_client.__name__):
        with patch.object(embedding_client.requests, "post", return_value=ok):
            embedding_client.embed_query(provider, "orders")
            embedding_client.embed_query(provider, "customers")
        with patch.object(embedding_client.requests, "post", return_value=refused), pytest.raises(requests.exceptions.HTTPError):
            embedding_client.embed_query(provider, "orders again")
    infos = [r.getMessage() for r in caplog.records if r.levelname == "INFO" and r.getMessage().startswith("embedding call:")]
    warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(infos) == 1
    assert len(warnings) == 1 and 'response: HTTP 403: {"error": "not allowed"}' in warnings[0]
    assert "error: HTTPError: 403 Client Error: Forbidden" in warnings[0]
