"""Resolves which LLM backend to talk to, and how to reach it.

Always speaks the OpenAI-compatible chat-completions API. Swap models or
providers by setting Flask config in ``superset_config.py`` - no code change
needed.

    # Default: local Ollama running gemma3:4b via its OpenAI-compatible API
    NLSQL_LLM_BASE_URL = "http://host.docker.internal:11434/v1"
    NLSQL_LLM_MODEL = "gemma3:4b"

    # Point at any other OpenAI-compatible endpoint instead
    NLSQL_LLM_BASE_URL = "https://openrouter.ai/api/v1"
    NLSQL_LLM_MODEL = "google/gemma-4-31b-it"
    NLSQL_LLM_API_KEY = "sk-or-..."  # or set NLSQL_LLM_API_KEY in the environment

    # How long to wait for a completion. Hosted providers answer a schema-grounded
    # request in seconds; a local model on consumer hardware can take minutes, so
    # this is a config key rather than a constant.
    NLSQL_LLM_TIMEOUT_SECONDS = 600

    # Ask for token usage on streamed calls (`stream_options.include_usage`), which is what puts
    # token counts in the call log. On by default; turn off for a server that rejects the option.
    NLSQL_LLM_REQUEST_USAGE = True

    # Tell the LLM endpoint which Superset user each call is for, as this HTTP header - for a
    # gateway that tracks usage or applies limits per user. Sent on embedding calls too. Off
    # unless set. The value is the username, percent-encoded (see `request_context.header_value`).
    NLSQL_LLM_USER_HEADER = "X-Superset-User-Name"

    # Turn the model's thinking on (True) or off (False) for every chat call: sent as OpenRouter's
    # `reasoning` object there, and as `chat_template_kwargs.enable_thinking` (vLLM, SGLang) to any
    # other endpoint. Unset or None sends neither, leaving the endpoint's own default.
    NLSQL_LLM_THINKING = True

    # Sampling sent with every chat call: temperature (0 to 2), nucleus sampling (above 0, at most
    # 1) and top-k sampling (a whole number above 0). Unset, calls to OpenRouter get 0.8 - or 1.0
    # with NLSQL_LLM_THINKING on - 0.95 and 64, the production model server's defaults, and other
    # endpoints get none, keeping their own; set, they're sent to any endpoint; None sends none.
    NLSQL_LLM_TEMPERATURE = 0.8
    NLSQL_LLM_TOP_P = 0.95
    NLSQL_LLM_TOP_K = 64

    # OpenRouter's `provider` routing object, sent with every chat call. Unset, calls to OpenRouter
    # stay on endpoints serving the model at bf16, production's precision - a call that fails is
    # retried on another bf16 endpoint, never one at another precision - and other endpoints get
    # none; set, it's sent to any endpoint; None or {} sends none.
    NLSQL_LLM_PROVIDER_ROUTING = {"quantizations": ["bf16"]}

    # How many times a chat call the endpoint rate-limits (HTTP 429) is tried again, waiting 2, 4, 8
    # then 16 seconds - or as long as its Retry-After asks, up to 30. 4 unless set; 0 turns it off.
    NLSQL_LLM_RATE_LIMIT_RETRIES = 4

    # A client certificate for an endpoint that wants one, and the CAs to trust for its own - see
    # `tls.py` for all four settings.
    NLSQL_LLM_CLIENT_CERT = "/app/certs/client.pem"
    NLSQL_LLM_CA_BUNDLE = "/app/certs/ca.pem"
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional
from urllib.parse import urlsplit

from . import settings
from .tls import TlsSettings, tls_settings, warn_if_unused

logger = logging.getLogger(__name__)

# Only for OpenRouter, whose providers serve one model at different precisions: another server
# may reject a `provider` field it doesn't know, which would fail every call.
_DEFAULT_OPENROUTER_ROUTING = {"quantizations": ["bf16"]}
# Only for OpenRouter, whose providers each have their own sampling defaults; another server's own
# defaults are left alone.
_DEFAULT_OPENROUTER_TEMPERATURE = 0.8
_DEFAULT_OPENROUTER_THINKING_TEMPERATURE = 1.0
_DEFAULT_OPENROUTER_TOP_P = 0.95
_DEFAULT_OPENROUTER_TOP_K = 64
_DEFAULT_RATE_LIMIT_RETRIES = settings.NLSQL_LLM_RATE_LIMIT_RETRIES.default

# What HTTP allows in a header name (RFC 9110's `token`).
_HEADER_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
# What the calls set themselves, which a username must never stand in for.
_RESERVED_HEADERS = {"authorization", "content-type", "content-length", "accept", "host", "transfer-encoding"}
_warned_header_names: set[str] = set()


@dataclass(frozen=True)
class LlmProvider:
    model: str
    base_url: str
    api_key: str = ""
    timeout_seconds: int = settings.NLSQL_LLM_TIMEOUT_SECONDS.default
    request_usage: bool = True
    #: The header the Superset user is sent as - empty for none (see `NLSQL_LLM_USER_HEADER`).
    user_header: str = ""
    #: The client certificate and CAs for an HTTPS endpoint (see `tls.py`).
    tls: TlsSettings = TlsSettings()
    #: Sent as `temperature` when set (see `NLSQL_LLM_TEMPERATURE`); None leaves the endpoint's default.
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    top_k: Optional[int] = None
    #: Sent as OpenRouter's `provider` object when set (see `NLSQL_LLM_PROVIDER_ROUTING`).
    provider_routing: Optional[Mapping[str, Any]] = field(default=None, hash=False)
    rate_limit_retries: int = _DEFAULT_RATE_LIMIT_RETRIES
    #: Thinking on or off when set (see `NLSQL_LLM_THINKING`); None leaves the endpoint's default.
    thinking: Optional[bool] = None
    #: Fields merged into each request's body - how a call asks for reasoning, say (see
    #: ``table_selection.with_reasoning``).
    extra_body: Mapping = field(default_factory=dict)


def resolve_llm_provider() -> LlmProvider:
    model = settings.NLSQL_LLM_MODEL.value()
    base_url = settings.NLSQL_LLM_BASE_URL.value()
    api_key = settings.NLSQL_LLM_API_KEY.value()
    timeout_seconds = settings.NLSQL_LLM_TIMEOUT_SECONDS.value()
    tls = tls_settings("NLSQL_LLM")
    warn_if_unused(tls, base_url)
    thinks = thinking()
    return LlmProvider(
        model=model,
        base_url=base_url,
        api_key=api_key,
        timeout_seconds=timeout_seconds,
        request_usage=bool(settings.NLSQL_LLM_REQUEST_USAGE.value()),
        user_header=user_header_name(),
        tls=tls,
        temperature=temperature(base_url, thinks),
        top_p=top_p(base_url),
        top_k=top_k(base_url),
        provider_routing=provider_routing(base_url),
        rate_limit_retries=rate_limit_retries(),
        thinking=thinks,
    )


def thinking() -> Optional[bool]:
    """`NLSQL_LLM_THINKING`: True or False, or None (send nothing) when it is unset, None, or -
    logged - not a bool."""
    value = settings.NLSQL_LLM_THINKING.value()
    if value is None or isinstance(value, bool):
        return value
    logger.warning("NLSQL_LLM_THINKING %r is not True or False; thinking is left to the endpoint", value)
    return None


def rate_limit_retries() -> int:
    """`NLSQL_LLM_RATE_LIMIT_RETRIES`: 4 when it is unset, and - logged - when it isn't a whole
    number from 0 up."""
    value = settings.NLSQL_LLM_RATE_LIMIT_RETRIES.value()
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    logger.warning(
        "NLSQL_LLM_RATE_LIMIT_RETRIES %r is not a whole number from 0 up; using %s", value, _DEFAULT_RATE_LIMIT_RETRIES
    )
    return _DEFAULT_RATE_LIMIT_RETRIES


def temperature(base_url: str, thinks: Optional[bool] = None) -> Optional[float]:
    """`NLSQL_LLM_TEMPERATURE` as a float (see `_sampling_setting`). OpenRouter's default is 1.0
    rather than 0.8 when thinking is on, as the production server's is."""
    default = _DEFAULT_OPENROUTER_THINKING_TEMPERATURE if thinks else _DEFAULT_OPENROUTER_TEMPERATURE
    return _sampling_setting(
        settings.NLSQL_LLM_TEMPERATURE, base_url, default, "a number from 0 to 2",
        lambda v: float(v) if _is_number(v) and 0 <= v <= 2 else None,
    )


def top_p(base_url: str) -> Optional[float]:
    """`NLSQL_LLM_TOP_P` as a float (see `_sampling_setting`)."""
    return _sampling_setting(
        settings.NLSQL_LLM_TOP_P, base_url, _DEFAULT_OPENROUTER_TOP_P, "a number above 0 and at most 1",
        lambda v: float(v) if _is_number(v) and 0 < v <= 1 else None,
    )


def top_k(base_url: str) -> Optional[int]:
    """`NLSQL_LLM_TOP_K` as an int (see `_sampling_setting`)."""
    return _sampling_setting(
        settings.NLSQL_LLM_TOP_K, base_url, _DEFAULT_OPENROUTER_TOP_K, "a whole number above 0",
        lambda v: v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None,
    )


def _sampling_setting(setting: settings.Setting, base_url: str, openrouter_default: Any, usable: str, parse) -> Any:
    """`setting` as `parse` reads it. Unset: `openrouter_default` for an OpenRouter
    endpoint, None (send none) for any other. None: None. The unset value too - logged - for a value
    `parse` can't use, which the endpoint would reject on every call."""
    default = openrouter_default if is_openrouter(base_url) else None
    if not setting.is_set():
        return default
    value = setting.value()
    if value is None:
        return None
    parsed = parse(value)
    if parsed is not None:
        return parsed
    logger.warning("%s %r is not %s; %s", setting.name, value, usable, "none is sent" if default is None else f"using {default}")
    return default


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def provider_routing(base_url: str) -> Optional[dict[str, Any]]:
    """`NLSQL_LLM_PROVIDER_ROUTING` as a dict. Unset: bf16 endpoints only for an OpenRouter
    endpoint, none for any other. None or empty: none. None too - logged, and left off
    rather than sent - for a value that isn't a mapping."""
    if not settings.NLSQL_LLM_PROVIDER_ROUTING.is_set():
        return dict(_DEFAULT_OPENROUTER_ROUTING) if is_openrouter(base_url) else None
    value = settings.NLSQL_LLM_PROVIDER_ROUTING.value()
    if not value:
        return None
    if isinstance(value, Mapping):
        return dict(value)
    logger.warning("NLSQL_LLM_PROVIDER_ROUTING %r is not a mapping; no provider routing is sent", value)
    return None


def is_openrouter(base_url: str) -> bool:
    host = (urlsplit(base_url).hostname or "").lower()
    return host == "openrouter.ai" or host.endswith(".openrouter.ai")


def user_header_name() -> str:
    """`NLSQL_LLM_USER_HEADER`, or "" when it is unset. Also "" - logged once, and left off rather
    than sent - for a name HTTP doesn't allow, which would fail every call made with it, and for one
    the calls set themselves (`Authorization`, say), which a username must never stand in for."""
    name = settings.NLSQL_LLM_USER_HEADER.value() or ""
    if not isinstance(name, str):
        name = ""
    name = name.strip()
    if not name:
        return ""
    problem = (
        "is not a valid HTTP header name"
        if not _HEADER_NAME.match(name)
        else "is a header the calls already send"
        if name.lower() in _RESERVED_HEADERS
        else None
    )
    if problem is None:
        return name
    if name not in _warned_header_names:
        _warned_header_names.add(name)
        logger.warning("NLSQL_LLM_USER_HEADER %r %s; the user is not being sent", name, problem)
    return ""
