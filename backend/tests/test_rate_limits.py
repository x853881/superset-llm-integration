"""A chat call the endpoint rate-limits (HTTP 429) is tried again, a few times, before it fails."""

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest
from flask import Flask

from waxwing.nltosqlandback import llm_client
from waxwing.nltosqlandback.llm_client import RateLimitedError
from waxwing.nltosqlandback.llm_provider import LlmProvider, rate_limit_retries


def _in(config, read, *args):
    """`read(*args)` with Superset's config set to `config`."""
    app = Flask(__name__)
    app.config.update(config)
    with app.app_context():
        return read(*args)


class _Handler(BaseHTTPRequestHandler):
    """Answers 429 to the first `limited` requests, then streams "SELECT 1". `limit_in_stream` sends
    the 429 as an error event in a 200 stream instead, as OpenRouter can; `text_first` streams some
    of the answer before that event."""

    limited = 0
    limit_in_stream = False
    text_first = False
    requests = 0

    def do_POST(self):  # noqa: N802
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        cls = type(self)
        cls.requests += 1
        rate_limited = cls.requests <= cls.limited
        if rate_limited and not cls.limit_in_stream:
            body = json.dumps({"error": {"code": 429, "message": "temporarily rate-limited upstream"}}).encode()
            self.send_response(429)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if rate_limited:
            if cls.text_first:
                self._send({"choices": [{"delta": {"content": "SELECT "}}]})
            self._send({"error": {"code": 429, "message": "temporarily rate-limited upstream"}})
            return
        for text in ("SELECT ", "1"):
            self._send({"choices": [{"delta": {"content": text}}]})
        self.wfile.write(b"data: [DONE]\n\n")

    def _send(self, payload):
        self.wfile.write(f"data: {json.dumps(payload)}\n\n".encode())

    def log_message(self, *_args):
        pass


@pytest.fixture
def endpoint():
    """A fake endpoint, and how to set how it behaves. Waits between retries are zero."""
    def configure(limited=0, limit_in_stream=False, text_first=False):
        _Handler.limited, _Handler.limit_in_stream, _Handler.text_first = limited, limit_in_stream, text_first
        _Handler.requests = 0

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with patch.object(llm_client, "FIRST_RATE_LIMIT_WAIT_SECONDS", 0):
        yield f"http://127.0.0.1:{server.server_port}", configure
    server.shutdown()


def test_a_rate_limited_call_is_tried_again_until_it_succeeds(endpoint, caplog):
    url, configure = endpoint
    configure(limited=2)
    with caplog.at_level(logging.INFO, logger="waxwing.nltosqlandback.llm_calls"):
        text = llm_client.complete(LlmProvider(model="m", base_url=url), "p")
    assert text == "SELECT 1"
    assert _Handler.requests == 3
    calls = [json.loads(r.getMessage()[len("llm_call "):]) for r in caplog.records if r.getMessage().startswith("llm_call ")]
    assert [c["outcome"] for c in calls] == ["ok"]


def test_a_rate_limit_inside_the_stream_is_tried_again_too(endpoint):
    url, configure = endpoint
    configure(limited=1, limit_in_stream=True)
    assert llm_client.complete(LlmProvider(model="m", base_url=url), "p") == "SELECT 1"
    assert _Handler.requests == 2


def test_it_gives_up_after_the_retries_it_is_allowed(endpoint):
    url, configure = endpoint
    configure(limited=10)
    with pytest.raises(RateLimitedError, match="429"):
        llm_client.complete(LlmProvider(model="m", base_url=url, rate_limit_retries=2), "p")
    assert _Handler.requests == 3


def test_no_retries_when_they_are_turned_off(endpoint):
    url, configure = endpoint
    configure(limited=1)
    with pytest.raises(RateLimitedError):
        llm_client.complete(LlmProvider(model="m", base_url=url, rate_limit_retries=0), "p")
    assert _Handler.requests == 1


def test_no_retry_once_part_of_the_answer_has_arrived(endpoint):
    url, configure = endpoint
    configure(limited=1, limit_in_stream=True, text_first=True)
    with pytest.raises(RateLimitedError):
        llm_client.complete(LlmProvider(model="m", base_url=url), "p")
    assert _Handler.requests == 1


def test_retry_after_is_read_in_seconds_only():
    assert llm_client._retry_after("3") == 3.0
    assert llm_client._retry_after(None) is None
    assert llm_client._retry_after("Wed, 21 Oct 2026 07:28:00 GMT") is None


def test_the_retry_setting_defaults_to_four_and_an_unusable_one_falls_back_to_it(caplog):
    assert _in({}, rate_limit_retries) == 4
    assert _in({"NLSQL_LLM_RATE_LIMIT_RETRIES": 0}, rate_limit_retries) == 0
    assert _in({"NLSQL_LLM_RATE_LIMIT_RETRIES": 6}, rate_limit_retries) == 6
    with caplog.at_level(logging.WARNING):
        assert _in({"NLSQL_LLM_RATE_LIMIT_RETRIES": -1}, rate_limit_retries) == 4
        assert _in({"NLSQL_LLM_RATE_LIMIT_RETRIES": "2"}, rate_limit_retries) == 4
    assert len(caplog.records) == 2
