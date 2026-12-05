"""Deterministic checks: useful for regression signals, not semantic grading."""
import unicodedata

def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())

def evaluate(answer, latency_ms, expect):
    sample = normalized(answer)
    checks = []
    for name in ("contains_all", "contains_any", "not_contains"):
        if name not in expect:
            continue
        expected = expect[name]
        found = [i + 1 for i, entry in enumerate(expected) if normalized(entry) in sample]
        missing = [i for i in range(1, len(expected) + 1) if i not in found]
        if name == "contains_all":
            passed = not missing
        elif name == "contains_any":
            passed = bool(found)
        else:
            passed = not found
        checks.append({"rule": name, "passed": passed, "matched_positions": found,
                       "unmatched_positions": missing})
    if "max_latency_ms" in expect:
        limit = expect["max_latency_ms"]
        checks.append({"rule": "max_latency_ms", "passed": latency_ms <= limit, "limit_ms": limit})
    return checks
