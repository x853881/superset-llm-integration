"""Turns text into an embedding vector via the OpenAI-compatible embeddings shape, which Ollama,
OpenAI, and OpenRouter all serve.

When `cache` is supplied, every embed call checks it first and records a
miss's result back into it - see ``embedding_cache.py`` for what "recording"
means (in-memory always, on-disk best-effort).
"""

from __future__ import annotations

import logging
from typing import Optional

import ssl

import requests
from requests.adapters import HTTPAdapter

from . import embedding_diagnostics, request_context, telemetry, tls
from .embedding_cache import EmbeddingCache
from .embedding_provider import EmbeddingProvider, cache_model

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_SECONDS = 10
READ_TIMEOUT_SECONDS = 60


def embed_document(provider: EmbeddingProvider, text: str, cache: Optional[EmbeddingCache] = None) -> list[float]:
    """Embeds `text` as a document being indexed (e.g. a table's description), applying the
    provider's document prefix and extra fields."""
    return _embed(provider, provider.model, provider.document_prefix + text, cache, provider.document_extra)


def embed_query(provider: EmbeddingProvider, text: str, cache: Optional[EmbeddingCache] = None) -> list[float]:
    """Embeds `text` as a search query, with the provider's query model, prefix and extra fields."""
    return _embed(provider, provider.query_model or provider.model, provider.query_prefix + text, cache, provider.query_extra)


def embed_documents(provider: EmbeddingProvider, texts: list[str]) -> list[list[float]]:
    """Embeds `texts` as documents in one call, in order - for many at once (a database's tables)."""
    inputs = [provider.document_prefix + text for text in texts]
    start_ns = telemetry.now_ns()
    usage: dict = {}
    summary = f"{len(inputs)} documents, {sum(len(text) for text in inputs):,} characters"
    try:
        vectors, usage = _request(provider, provider.model, inputs, provider.document_extra)
        if len(vectors) != len(inputs):
            raise RuntimeError(f"The embedding backend returned {len(vectors)} vectors for {len(inputs)} documents.")
        _record(provider, provider.model, summary, start_ns, "ok", usage)
        return vectors
    except Exception as ex:
        _record(provider, provider.model, summary, start_ns, "error", usage, str(ex))
        raise


def _embed(provider: EmbeddingProvider, model: str, text: str, cache: Optional[EmbeddingCache], extra: dict) -> list[float]:
    kept_as = cache_model(model, extra)
    if cache is not None:
        cached = cache.get(text, kept_as)
        if cached is not None:
            logger.info("embedding_cache_hit model=%s input_chars=%d", model, len(text))
            return cached

    start_ns = telemetry.now_ns()
    usage: dict = {}
    try:
        vectors, usage = _request(provider, model, text, extra)
        vector = vectors[0] if vectors else []
        _record(provider, model, text, start_ns, "ok", usage)
        if cache is not None:
            cache.put(text, kept_as, vector)
        return vector
    except Exception as ex:
        _record(provider, model, text, start_ns, "error", usage, str(ex))
        raise


def _record(
    provider: EmbeddingProvider, model: str, text: str, start_ns: int, outcome: str, usage: dict, error: Optional[str] = None
) -> None:
    """Logs the call (see `telemetry`) - an embedding call costs tokens like any other."""
    input_tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else None
    telemetry.record_llm_call(telemetry.LlmCallRecord(
        operation="embeddings",
        request_model=model,
        base_url=provider.base_url,
        start_ns=start_ns,
        end_ns=telemetry.now_ns(),
        outcome=outcome,
        purpose="embed",
        stream=False,
        input_tokens=int(input_tokens) if isinstance(input_tokens, (int, float)) else None,
        total_tokens=usage.get("total_tokens") if isinstance(usage, dict) else None,
        prompt_chars=len(text),
        error=error,
        prompt=text,
    ))


def _request(provider: EmbeddingProvider, model: str, text: str | list[str], extra: dict) -> tuple[list[list[float]], dict]:
    # Authorization only when there is a key to send - see the note in llm_client._request.
    headers = request_context.user_headers(provider.user_header)
    if provider.api_key:
        headers["Authorization"] = f"Bearer {provider.api_key}"
    url = f"{provider.base_url.rstrip('/')}/embeddings"
    call = dict(headers=headers, json={**extra, "model": model, "input": text}, timeout=(CONNECT_TIMEOUT_SECONDS, READ_TIMEOUT_SECONDS))
    first = _diagnose(embedding_diagnostics.first_use, provider, url, headers, call["json"])
    if first:
        logger.info("%s", first)
    response = None
    try:
        context = tls.ssl_context(provider.tls) if url.lower().startswith("https:") else None
        if context is None:
            response = requests.post(url, **call)
        else:
            # requests' own `cert=` can't take a key's password, so the call goes with the same context
            # as the LLM's. `verify` still names the bundle, or requests would add its own CAs to it.
            with requests.Session() as session:
                session.mount("https://", _ContextAdapter(context))
                response = session.post(url, verify=provider.tls.ca_bundle or True, **call)
        response.raise_for_status()
    except Exception as ex:
        logger.warning("%s", _diagnose(embedding_diagnostics.failure, provider, url, headers, call["json"], ex, response))
        ex.embedding_call_logged = True  # type: ignore[attr-defined]
        raise
    body = response.json()
    # A router (OpenRouter among them) can report an upstream failure this way even on an
    # HTTP-success response - surface its actual message rather than returning an empty vector.
    error = body.get("error")
    if error:
        message = error.get("message") if isinstance(error, dict) else str(error)
        raise RuntimeError(message or "The embedding backend returned an error.")
    usage = body.get("usage") or {}
    data = sorted(body.get("data") or [], key=lambda item: item.get("index", 0))
    return [item.get("embedding", []) for item in data], usage


def _diagnose(describe, *args) -> Optional[str]:
    try:
        return describe(*args)
    except Exception as ex:  # noqa: BLE001 - a diagnostic must never stop the call
        return f"embedding call: couldn't describe it ({type(ex).__name__}: {ex})"


class _ContextAdapter(HTTPAdapter):
    """Makes every HTTPS connection - through a proxy too - with `context`."""

    def __init__(self, context: ssl.SSLContext):
        self._context = context
        super().__init__()

    def init_poolmanager(self, *args, **kwargs):
        kwargs["ssl_context"] = self._context
        return super().init_poolmanager(*args, **kwargs)

    def proxy_manager_for(self, proxy, **proxy_kwargs):
        proxy_kwargs["ssl_context"] = self._context
        return super().proxy_manager_for(proxy, **proxy_kwargs)
