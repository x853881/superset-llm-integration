"""What an embedding call was made with, logged so a failing call can be looked into on site.

The block says where the call went, which headers it sent (never a key), the client certificate and
the chain it sends, which CAs it trusted, any proxy, how the LLM calls differ, and a curl command that makes the same
call. It's logged at INFO the first time each setup is used, and at WARNING with the error whenever a
call fails. When the server's certificate wasn't trusted, it also says who issued the certificate
the server presented, read from a handshake that sends nothing. When the server turned us down with
a TLS alert, it says what that alert means.

The embedding calls go through `requests` and the LLM calls through `http.client`, which differ in
two ways that matter here:
- `requests` follows the proxy environment variables (`HTTPS_PROXY`, `NO_PROXY`); `http.client`
  never uses a proxy.
- With no CA bundle and no client certificate set, `requests` trusts only its own bundle
  (`certifi`, or `REQUESTS_CA_BUNDLE`), not the system's store, which `http.client` uses.
"""

from __future__ import annotations

import http.client
import json
import os
import platform
import re
import shlex
import socket
import ssl
import tempfile
from typing import Any, Optional
from urllib.parse import urlsplit, urlunsplit

import requests

from . import settings, tls
from .embedding_provider import EmbeddingProvider

_logged: set[tuple] = set()

_PROXY_VARIABLES = ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")
_CA_VARIABLES = ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR")


def first_use(provider: EmbeddingProvider, url: str, headers: dict, body: dict) -> Optional[str]:
    """The block for this setup the first time it's used in this process, otherwise None."""
    key = (url, provider.tls, tuple(sorted(headers)), body.get("model"), _proxy(url))
    if key in _logged:
        return None
    _logged.add(key)
    return describe(provider, url, headers, body)


def failure(provider: EmbeddingProvider, url: str, headers: dict, body: dict, error: BaseException, response: Any = None) -> str:
    """The block for a failed call, with the error, and what the server presented when its
    certificate wasn't trusted."""
    block = describe(provider, url, headers, body).replace("embedding call:", "embedding call failed:", 1)
    lines = [block, f"  error: {_error_chain(error)}"]
    alert = _server_alert(error)
    if alert:
        lines.append(f"  what it means: {alert}")
    if response is not None:
        text = (getattr(response, "text", "") or "").strip().replace("\n", " ")
        lines.append(f"  response: HTTP {getattr(response, 'status_code', '?')}: {text[:500] or '(empty body)'}")
    if _verify_failure(error) is not None:
        lines.append(f"  server's certificate: {presented_certificate(url, _proxy(url))}")
    return "\n".join(lines)


def describe(provider: EmbeddingProvider, url: str, headers: dict, body: dict) -> str:
    proxy = _proxy(url)
    inputs = body.get("input")
    texts = inputs if isinstance(inputs, list) else [inputs or ""]
    extra = {k: v for k, v in body.items() if k not in ("model", "input")}
    lines = [
        f"embedding call: POST {url}",
        f"  model: {body.get('model')}; extra fields: {json.dumps(extra) if extra else 'none'};"
        f" input: {len(texts)} text(s), {sum(len(str(t)) for t in texts):,} characters",
        f"  headers: {_headers(headers)}",
        f"  client certificate: {_client_certificate(provider.tls)}",
        f"  client certificate sends: {_client_chain(provider.tls.client_cert)}",
        f"  trusts: {_trust(provider.tls, url)}",
        f"  proxy: {_proxy_text(proxy)}",
        f"  environment: {_environment()}",
        f"  differs from the LLM calls: {_llm_difference(url, provider.tls, proxy)}",
        f"  versions: Python {platform.python_version()}, {ssl.OPENSSL_VERSION}, requests {requests.__version__},"
        f" urllib3 {_version('urllib3')}, certifi {_version('certifi')}",
        f"  same call with curl (input shortened): {curl(provider, url, headers, body, proxy)}",
    ]
    return "\n".join(lines)


def curl(provider: EmbeddingProvider, url: str, headers: dict, body: dict, proxy: Optional[str]) -> str:
    """A curl command for the same call: same URL, certificates, trust, proxy and headers, with the
    input cut to a test string and any key left as an environment variable."""
    parts = ["curl", "-sS", "-X", "POST", url]
    https = url.lower().startswith("https:")
    trust = provider.tls.ca_bundle if _context_used(provider.tls, url) else (None if provider.tls.configured or not https else _requests_bundle())
    if trust:
        parts += ["--cacert", trust]
    if provider.tls.client_cert:
        parts += ["--cert", provider.tls.client_cert]
    if provider.tls.client_key:
        parts += ["--key", provider.tls.client_key]
    parts += ["--proxy", _redact_url(proxy)] if proxy else ["--noproxy", "*"]
    command = " ".join(shlex.quote(part) for part in parts)
    if provider.tls.key_password:
        command += " --pass \"$KEY_PASSWORD\""
    for name, value in headers.items():
        if name.lower() == "authorization":
            command += ' -H "Authorization: Bearer $NLSQL_EMBEDDING_API_KEY"'
        else:
            command += " -H " + shlex.quote(f"{name}: {value}")
    command += " -H 'Content-Type: application/json'"
    command += " --data " + shlex.quote(json.dumps({**body, "input": "test"}))
    return command


def presented_certificate(url: str, proxy: Optional[str]) -> str:
    """Who the certificate the server presents is for and who issued it, from a handshake that
    checks nothing and sends no request, client certificate or header."""
    parts = urlsplit(url)
    host, port = parts.hostname or "", parts.port or 443
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    try:
        if proxy and urlsplit(proxy).scheme == "http":
            via = urlsplit(proxy)
            conn = http.client.HTTPSConnection(via.hostname, via.port or 80, timeout=10, context=context)
            conn.set_tunnel(host, port)
            conn.connect()
            der = conn.sock.getpeercert(binary_form=True)
            conn.close()
        else:
            with socket.create_connection((host, port), timeout=10) as raw:
                with context.wrap_socket(raw, server_hostname=host) as wrapped:
                    der = wrapped.getpeercert(binary_form=True)
    except Exception as ex:  # noqa: BLE001 - only a diagnostic
        return f"couldn't fetch it ({ex})"
    if not der:
        return "none presented"
    try:
        cert = _decode(der)
    except Exception as ex:  # noqa: BLE001
        return f"presented, but couldn't be read ({ex})"
    subject, issuer = _name(cert.get("subject", ())), _name(cert.get("issuer", ()))
    names = [value for kind, value in cert.get("subjectAltName", ()) if kind in ("DNS", "IP Address")]
    return (
        f"for {subject}"
        + (f" (names {', '.join(names)})" if names else "")
        + f", issued by {issuer}"
        + (" (by itself)" if issuer == subject else "")
        + f", valid until {cert.get('notAfter', '?')}"
        + (", through the proxy" if proxy else "")
    )


def _decode(der: bytes) -> dict:
    """The certificate's fields, as `getpeercert()` gives them for a checked one."""
    with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as handle:
        handle.write(ssl.DER_cert_to_PEM_cert(der))
    try:
        return ssl._ssl._test_decode_cert(handle.name)  # type: ignore[attr-defined]
    finally:
        os.unlink(handle.name)


_SHORT = {"commonName": "CN", "organizationName": "O", "organizationalUnitName": "OU", "countryName": "C",
          "localityName": "L", "stateOrProvinceName": "ST", "domainComponent": "DC"}


def _name(parts) -> str:
    return ", ".join(f"{_SHORT.get(key, key)}={value}" for rdn in parts for key, value in rdn) or "(empty)"


def _context_used(settings_: tls.TlsSettings, url: str) -> bool:
    return settings_.configured and url.lower().startswith("https:")


def _trust(settings_: tls.TlsSettings, url: str) -> str:
    if not url.lower().startswith("https:"):
        return "nothing to check (not HTTPS)"
    if settings_.ca_bundle:
        return f"only {settings_.ca_bundle} ({_from(settings_, 'CA_BUNDLE')}): {_bundle_summary(settings_.ca_bundle)}"
    bundle = _requests_bundle()
    if settings_.configured:
        return f"the system's store ({_system_store()}) and requests' bundle {bundle}, since no CA bundle is set"
    return (
        f"requests' bundle only, {bundle}: {_bundle_summary(bundle)}. Not the system's store ({_system_store()}),"
        " because no CA bundle or client certificate is set"
    )


def _client_certificate(settings_: tls.TlsSettings) -> str:
    if not settings_.client_cert:
        return "none"
    key = f"key {settings_.client_key} ({_from(settings_, 'CLIENT_KEY')})" if settings_.client_key else "key in the same file"
    password = "key password set" if settings_.key_password else "no key password"
    return f"{settings_.client_cert} ({_from(settings_, 'CLIENT_CERT')}), {key}, {password}"


def _client_chain(path: str) -> str:
    """The certificates in the client certificate file, in the order they're sent, with who issued
    each - never the key, which may be in the same file."""
    if not path:
        return "nothing"
    try:
        with open(path, encoding="ascii", errors="replace") as handle:
            text = handle.read()
    except OSError as ex:
        return f"can't read it ({ex.strerror})"
    blocks = re.findall(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", text, re.S)
    if not blocks:
        return "no PEM certificates found in the file"
    described = []
    for block in blocks:
        try:
            cert = _decode(ssl.PEM_cert_to_DER_cert(block))
        except Exception as ex:  # noqa: BLE001
            described.append(f"(unreadable: {ex})")
            continue
        subject, issuer = _name(cert.get("subject", ())), _name(cert.get("issuer", ()))
        described.append(f"{subject}, issued by {issuer}, valid until {cert.get('notAfter', '?')}")
    note = ""
    if len(blocks) == 1 and " issued by " in described[0]:
        subject, _, rest = described[0].partition(", issued by ")
        if not rest.startswith(subject + ","):
            note = " (only this one: the service has to know its issuer itself, as no intermediate is sent)"
    return "; then ".join(described) + note


_ALERTS = {
    "UNKNOWN_CA": "the model service turned down our client certificate: it doesn't know the CA that issued it."
    " Compare 'client certificate sends' with the CAs the service accepts for this host"
    " (openssl s_client -connect <host>:443 -cert <file> lists them as 'Acceptable client certificate CA names').",
    "CERTIFICATE_REQUIRED": "the model service wanted a client certificate and got none.",
    "HANDSHAKE_FAILURE": "the model service ended the handshake: often no client certificate, or one it can't use.",
    "BAD_CERTIFICATE": "the model service turned down our client certificate as bad (wrong key, or a broken chain).",
    "CERTIFICATE_EXPIRED": "the model service says our client certificate has expired.",
    "CERTIFICATE_REVOKED": "the model service says our client certificate has been revoked.",
    "UNSUPPORTED_CERTIFICATE": "the model service can't use our client certificate's type or purpose.",
    "ACCESS_DENIED": "the model service accepted our client certificate but doesn't allow it here.",
}


def _server_alert(error: BaseException) -> Optional[str]:
    """What a TLS alert the server sent means: the server refusing us, not us refusing it."""
    seen, current = set(), error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        match = re.search(r"(?:TLSV1|SSLV3|TLSV13)_ALERT_([A-Z_]+)", f"{getattr(current, 'reason', '') or ''} {current}", re.I)
        if match:
            return _ALERTS.get(match.group(1).upper(), f"the model service sent a TLS alert ({match.group(1).lower()}).")
        current = _inner(current)
    return None


def _from(settings_: tls.TlsSettings, name: str) -> str:
    try:
        own = settings.named(f"NLSQL_EMBEDDING_{name}").value()
    except Exception:  # noqa: BLE001
        own = None
    return f"NLSQL_EMBEDDING_{name}" if own else f"{settings_.prefix}_{name}"


def _bundle_summary(path: str) -> str:
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError as ex:
        return f"can't read it ({ex.strerror})"
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        context.load_verify_locations(cadata=data.decode("ascii", "replace"))
    except (ssl.SSLError, ValueError) as ex:
        return f"couldn't read its certificates ({ex})"
    subjects = [_name(cert.get("subject", ())) for cert in context.get_ca_certs()]
    shown = "; ".join(subjects[:5]) + (f"; and {len(subjects) - 5} more" if len(subjects) > 5 else "")
    return f"{len(subjects)} certificate(s): {shown}"


def _headers(headers: dict) -> str:
    shown = [f"{name}: {'Bearer (key set, not shown)' if name.lower() == 'authorization' else value}" for name, value in headers.items()]
    if not any(name.lower() == "authorization" for name in headers):
        shown.append("no Authorization (no key)")
    return "; ".join(shown + ["Content-Type: application/json"])


def _proxy(url: str) -> Optional[str]:
    try:
        return requests.utils.select_proxy(url, requests.utils.get_environ_proxies(url))
    except Exception:  # noqa: BLE001
        return None


def _proxy_text(proxy: Optional[str]) -> str:
    if proxy:
        return f"{_redact_url(proxy)}, from the environment"
    no_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy")
    return "none" + (f" (NO_PROXY covers it: {no_proxy})" if no_proxy and _any_proxy_set() else "")


def _any_proxy_set() -> bool:
    return any(os.environ.get(name) for name in _PROXY_VARIABLES[:4])


def _environment() -> str:
    found = [f"{name}={_redact_url(os.environ[name])}" for name in _PROXY_VARIABLES + _CA_VARIABLES if os.environ.get(name)]
    return ", ".join(found) or "no proxy or CA variables set"


def _llm_difference(url: str, embedding_tls: tls.TlsSettings, proxy: Optional[str]) -> str:
    try:
        llm_url = str(settings.NLSQL_LLM_BASE_URL.value() or "")
        llm_tls = tls.tls_settings("NLSQL_LLM")
    except Exception as ex:  # noqa: BLE001
        return f"couldn't read the LLM settings ({ex})"
    differences = []
    if (urlsplit(url).hostname, urlsplit(url).port) != (urlsplit(llm_url).hostname, urlsplit(llm_url).port):
        differences.append(f"another host (LLM: {_redact_url(llm_url)})")
    if proxy:
        differences.append("this goes through the proxy; the LLM calls never use one")
    if (embedding_tls.ca_bundle, embedding_tls.client_cert, embedding_tls.client_key) != (llm_tls.ca_bundle, llm_tls.client_cert, llm_tls.client_key):
        differences.append(f"other certificate settings (LLM trusts {llm_tls.ca_bundle or 'the system store'})")
    if not embedding_tls.configured and url.lower().startswith("https:"):
        differences.append("this trusts requests' bundle; the LLM calls trust the system store")
    return "; ".join(differences) or "none: same host, no proxy, same certificates and trust"


def _requests_bundle() -> str:
    return os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get("CURL_CA_BUNDLE") or requests.utils.DEFAULT_CA_BUNDLE_PATH


def _system_store() -> str:
    paths = ssl.get_default_verify_paths()
    return ", ".join(path for path in (paths.cafile, paths.capath) if path) or "none found"


def _redact_url(value: Optional[str]) -> str:
    if not value or "@" not in value:
        return value or ""
    parts = urlsplit(value)
    if not parts.hostname:
        return value
    netloc = parts.hostname + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


def _version(module: str) -> str:
    try:
        return __import__(module).__version__
    except Exception:  # noqa: BLE001
        return "?"


def _error_chain(error: BaseException) -> str:
    messages, seen, current = [], set(), error
    while current is not None and id(current) not in seen and len(messages) < 6:
        seen.add(id(current))
        if not messages or str(current) not in messages[-1]:
            messages.append(f"{type(current).__name__}: {current}")
        current = _inner(current)
    verify = _verify_failure(error)
    if verify is not None:
        messages.append(f"certificate check: {verify.verify_message} (OpenSSL code {verify.verify_code})")
    return " <- ".join(messages)


def _verify_failure(error: BaseException) -> Optional[ssl.SSLCertVerificationError]:
    seen, current = set(), error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            return current
        current = _inner(current)
    return None


def _inner(error: BaseException) -> Optional[BaseException]:
    reason = getattr(error, "reason", None)
    if isinstance(reason, BaseException):
        return reason
    if error.args and isinstance(error.args[0], BaseException):
        return error.args[0]
    return error.__cause__ or error.__context__
