"""Small, synchronous adapter for non-streaming HTTP chatbot endpoints."""
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from .config import ConfigError, TOKEN, expand_body

MAX_RESPONSE_BYTES = 1_048_576

class CallError(RuntimeError):
    """A response could not be used for evaluation."""

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def response_text(raw, spec):
    if spec["format"] == "text":
        answer = raw
    else:
        try:
            answer = json.loads(raw)
        except ValueError as exc:
            raise CallError("Endpoint did not return valid JSON.") from exc
        for part in spec["path"]:
            try:
                if isinstance(part, str) and isinstance(answer, dict):
                    answer = answer[part]
                elif type(part) is int and isinstance(answer, list):
                    answer = answer[part]
                else:
                    raise TypeError
            except (KeyError, IndexError, TypeError) as exc:
                raise CallError("Configured response.path does not exist in this response.") from exc
    if not isinstance(answer, str) or not answer.strip():
        raise CallError("Configured response field must be a non-empty string.")
    return answer

class HttpChatbot:
    def __init__(self, config, url=None):
        self.spec = config
        self.url = url if url is not None else config["url"]
        try:
            parts = urllib.parse.urlsplit(self.url)
            host = parts.hostname
            _ = parts.port
        except ValueError as exc:
            raise ConfigError("Use a valid absolute http:// or https:// URL.") from exc
        if parts.scheme not in {"http", "https"} or not host or parts.fragment or parts.username or parts.password:
            raise ConfigError("Use a valid http(s) URL without embedded credentials or a fragment.")
        if parts.scheme == "http" and host not in {"localhost", "127.0.0.1", "::1"}:
            raise ConfigError("Use HTTPS for remote endpoints. HTTP is allowed only on loopback.")
        self.headers = {"Content-Type": "application/json", "Accept": "application/json, text/plain"}
        def env_value(match):
            value = os.getenv(match[1])
            if not value:
                raise ConfigError(f"Environment variable {match[1]} is required for a request header.")
            return value
        for key, value in config.get("headers", {}).items():
            resolved = TOKEN.sub(env_value, value)
            if any(ord(c) < 32 or ord(c) == 127 for c in resolved):
                raise ConfigError(f"Invalid control character in header {key}.")
            try:
                resolved.encode("latin-1")
            except UnicodeEncodeError as exc:
                raise ConfigError(f"Invalid non-Latin-1 value in HTTP header {key}.") from exc
            old = next((k for k in self.headers if k.lower() == key.lower()), None)
            if old is not None:
                del self.headers[old]
            self.headers[key] = resolved
        # Do not discover or reuse system proxies; auth goes only to the supplied endpoint.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())

    def ask(self, case):
        body = expand_body(self.spec["body"], {"message": case["message"], "case_id": case["id"]})
        started = time.monotonic()
        try:
            request = urllib.request.Request(
                self.url, data=json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8"),
                headers=self.headers, method="POST"
            )
            with self.opener.open(request, timeout=self.spec.get("timeout_seconds", 15)) as handle:
                stream_type = handle.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if stream_type in {"text/event-stream", "application/x-ndjson", "application/ndjson"}:
                    raise CallError("Streaming response detected. Use a non-streaming adapter endpoint.")
                data = handle.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            exc.close()
            message = f"HTTP {exc.code}."
            if 300 <= exc.code < 400:
                message += " Redirects are not followed; configure the final endpoint."
            raise CallError(message) from exc
        except (OSError, http.client.HTTPException, ValueError) as exc:
            raise CallError(f"Request failed ({type(exc).__name__}). Check endpoint, TLS and timeout.") from exc
        if len(data) > MAX_RESPONSE_BYTES:
            raise CallError("Response exceeded the 1 MiB limit.")
        try:
            decoded = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise CallError("Response must be UTF-8.") from exc
        return response_text(decoded, self.spec["response"]), round((time.monotonic() - started) * 1000, 2)
