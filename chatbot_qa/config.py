"""Load and validate user-authored JSON configuration."""
import json
import math
import re
from pathlib import Path

RULES = ("contains_all", "contains_any", "not_contains")
TOKEN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
HEADER = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
BLOCKED_HEADERS = {"host", "content-length", "transfer-encoding", "connection"}

class ConfigError(ValueError):
    """The local adapter or suite configuration is invalid."""

def load_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc

def obj(value, context):
    if not isinstance(value, dict):
        raise ConfigError(f"{context} must be an object.")
    return value

def string(value, context):
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{context} must be a non-empty string.")
    return value

def keys(mapping, allowed, context):
    extra = set(mapping) - set(allowed)
    if extra:
        raise ConfigError(f"{context}: unknown field(s): {', '.join(sorted(extra))}.")

def expand_body(value, replacements):
    """Substitute values before JSON encoding; never substitute JSON keys."""
    if isinstance(value, str):
        return TOKEN.sub(lambda m: replacements[m[1]] if m[1] in replacements else m[0], value)
    if isinstance(value, list):
        return [expand_body(x, replacements) for x in value]
    if isinstance(value, dict):
        return {k: expand_body(v, replacements) for k, v in value.items()}
    return value

def walk_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for value1 in value.values():
            yield from walk_strings(value1)
    elif isinstance(value, list):
        for value1 in value:
            yield from walk_strings(value1)

def adapter(path):
    data = obj(load_json(path), "adapter")
    keys(data, {"url", "timeout_seconds", "headers", "body", "response"}, "adapter")
    string(data.get("url"), "adapter.url")
    timeout = data.get("timeout_seconds", 15)
    if (isinstance(timeout, bool) or not isinstance(timeout, (float, int))
            or not 0 < timeout <= 120 or not math.isfinite(timeout)):
        raise ConfigError("timeout_seconds must be greater than 0 and at most 120.")
    headers = obj(data.get("headers", {}), "headers")
    lowered = set()
    for name, val in headers.items():
        if not HEADER.fullmatch(name) or name.lower() in BLOCKED_HEADERS:
            raise ConfigError(f"Invalid or reserved HTTP header name: {name!r}.")
        if name.lower() in lowered:
            raise ConfigError(f"Duplicate HTTP header name: {name!r}.")
        lowered.add(name.lower())
        string(val, f"headers.{name}")
    body = obj(data.get("body"), "body")
    placeholders = set().union(*(set(TOKEN.findall(s)) for s in walk_strings(body)))
    if "message" not in placeholders or placeholders - {"message", "case_id"}:
        raise ConfigError("body must contain ${message}; only message and case_id are supported placeholders.")
    response = obj(data.get("response"), "response")
    keys(response, {"format", "path"}, "response")
    fmt = response.get("format")
    if fmt not in ("json", "text"):
        raise ConfigError("response.format must be json or text.")
    if fmt == "json":
        path_parts = response.get("path")
        if not isinstance(path_parts, list) or any(
            not ((isinstance(part, str) and part)
                 or (type(part) is int and part >= 0)) for part in path_parts
        ):
            raise ConfigError("response.path must be a JSON array of object keys or non-negative array indexes.")
    elif "path" in response:
        raise ConfigError("response.path applies only to JSON responses.")
    return data

def suite(path):
    data = obj(load_json(path), "suite")
    keys(data, {"name", "cases"}, "suite")
    string(data.get("name"), "suite.name")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ConfigError("suite.cases must be a non-empty list.")
    seen = set()
    for i, raw in enumerate(cases, 1):
        case = obj(raw, f"case {i}")
        keys(case, {"id", "message", "expect", "description"}, f"case {i}")
        case_id = string(case.get("id"), f"case {i}.id")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", case_id):
            raise ConfigError(f"Invalid case ID: {case_id!r}.")
        if case_id in seen:
            raise ConfigError(f"Duplicate case ID: {case_id!r}.")
        seen.add(case_id)
        string(case.get("message"), f"{case_id}.message")
        if "description" in case:
            string(case["description"], f"{case_id}.description")
        expect = obj(case.get("expect"), f"{case_id}.expect")
        keys(expect, {*RULES, "max_latency_ms"}, f"{case_id}.expect")
        if not expect:
            raise ConfigError(f"{case_id}.expect needs at least one check.")
        for rule in RULES:
            if rule in expect:
                values = expect[rule]
                if not isinstance(values, list) or not values:
                    raise ConfigError(f"{case_id}.{rule} must be a non-empty list.")
                for value in values:
                    string(value, f"{case_id}.{rule}")
        if "max_latency_ms" in expect:
            limit = expect["max_latency_ms"]
            if type(limit) is not int or limit <= 0:
                raise ConfigError(f"{case_id}.max_latency_ms must be a positive integer.")
    return data
