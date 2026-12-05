"""Command-line entry point for chatbot-qa-kit."""
import argparse
import json
import sys
from pathlib import Path

from . import config
from .assertions import evaluate
from .transport import CallError, HttpChatbot

def run(args):
    settings = config.adapter(args.adapter)
    suite = config.suite(args.suite)
    all_cases = suite["cases"]
    if args.case:
        requested = set(args.case)
        missing = requested - {case["id"] for case in all_cases}
        if missing:
            raise config.ConfigError("Unknown case ID(s): " + ", ".join(sorted(missing)))
        all_cases = [case for case in all_cases if case["id"] in requested]
    chatbot = HttpChatbot(settings, args.url)
    results = []
    for case in all_cases:
        entry = {"id": case["id"]}
        try:
            answer, latency = chatbot.ask(case)
            checks = evaluate(answer, latency, case["expect"])
            entry.update(status="pass" if all(x["passed"] for x in checks) else "fail",
                         latency_ms=latency, checks=checks)
            if args.include_answers:
                entry["answer"] = answer
        except CallError as exc:
            entry.update(status="error", error=str(exc))
        results.append(entry)
        details = entry.get("error") or ", ".join(
            c["rule"] for c in entry.get("checks", []) if not c["passed"]
        )
        print(f"{entry['status'].upper():5} {case['id']}" + (f"  ({details})" if details else ""))
    counts = {name: sum(row["status"] == name for row in results)
              for name in ("pass", "fail", "error")}
    print(f"\n{suite['name']}: {counts['pass']}/{len(results)} passed; "
          f"{counts['fail']} failed; {counts['error']} errors.")
    if args.report:
        file = Path(args.report)
        protected = {Path(args.adapter).resolve(), Path(args.suite).resolve()}
        if file.resolve() in protected:
            raise config.ConfigError("--report must not overwrite your adapter or suite.")
        try:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps({"schema_version": 1, "suite": suite["name"],
                                        "summary": counts, "cases": results},
                                       indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError as exc:
            raise config.ConfigError(f"Could not write report: {exc}") from exc
        print(f"Report: {file}")
    return 1 if counts["fail"] or counts["error"] else 0

def main(argv=None):
    parser = argparse.ArgumentParser(description="Run functional checks against an HTTP chatbot.")
    parser.add_argument("--adapter", required=True, help="Path to the JSON HTTP adapter configuration.")
    parser.add_argument("--suite", required=True, help="Path to the JSON test cases.")
    parser.add_argument("--url", help="Override the adapter endpoint.")
    parser.add_argument("--case", action="append", help="Run only this ID; may be repeated.")
    parser.add_argument("--report", help="Write a JSON results file to this path.")
    parser.add_argument("--include-answers", action="store_true",
                        help="Include raw replies in a JSON report; do not commit or share them blindly.")
    args = parser.parse_args(argv)
    if args.include_answers and not args.report:
        parser.error("--include-answers requires --report")
    if args.report and Path(args.report).resolve() in {Path(args.adapter).resolve(), Path(args.suite).resolve()}:
        parser.error("--report must not overwrite your adapter or suite")
    try:
        return run(args)
    except config.ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
