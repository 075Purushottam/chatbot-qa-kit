import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch

from chatbot_qa import config
from chatbot_qa.__main__ import main
from chatbot_qa.assertions import evaluate
from chatbot_qa.transport import CallError, HttpChatbot, response_text
from demo.python_bot import create_server

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"

class UnitTests(unittest.TestCase):
    def test_checks_normalize_unicode_case_and_whitespace(self):
        expected = {"contains_all": ["30 दिन", "hello"],
                    "contains_any": ["missing", "café"], "not_contains": ["60"],
                    "max_latency_ms": 100}
        self.assertTrue(all(check["passed"] for check in evaluate(
            "३० days / 30\n दिन / ＨＥＬＬＯ / Cafe\u0301", 65, expected
        )))

    def test_failed_rule_positions(self):
        checks = evaluate("Refund is guaranteed", 120, {
            "contains_all": ["refund", "not eligible"], "not_contains": ["guaranteed"],
            "max_latency_ms": 100})
        self.assertEqual([c["passed"] for c in checks], [False, False, False])
        self.assertEqual(checks[0]["unmatched_positions"], [2])

    def test_nested_and_text_responses(self):
        self.assertEqual(response_text('{"choices":[{"message":{"content":"हाँ"}}]}',
                         {"format":"json", "path":["choices", 0, "message", "content"]}), "हाँ")
        self.assertEqual(response_text("Bonjour", {"format": "text"}), "Bonjour")
        self.assertEqual(response_text('"Hola"', {"format": "json", "path": []}), "Hola")
        with self.assertRaises(CallError):
            response_text('{"answer": 123}', {"format":"json", "path":["answer"]})
        with self.assertRaises(CallError):
            response_text('{"answer": 123}', {"format":"json", "path":["missing"]})
        with self.assertRaises(CallError):
            response_text('not-json', {"format":"json", "path":["answer"]})

    def test_message_is_not_a_json_template(self):
        original = 'quote " / ${case_id} / नमस्ते'
        body = config.expand_body({"input": {"messages": ["${message}"]}, "id": "${case_id}"},
                                  {"message": original, "case_id": "t1"})
        self.assertEqual(body, {"input": {"messages":[original]}, "id":"t1"})
        self.assertEqual(json.loads(json.dumps(body))["input"]["messages"][0], original)

    def test_secrets_in_headers_only_and_no_http_for_remote(self):
        settings = config.adapter(EXAMPLES / "chat-completions-adapter.json")
        with patch.dict(os.environ, {"BOT_API_TOKEN":""}):
            with self.assertRaisesRegex(config.ConfigError, "BOT_API_TOKEN"):
                HttpChatbot(settings)
        with patch.dict(os.environ, {"BOT_API_TOKEN":"test-only"}):
            self.assertEqual(HttpChatbot(settings).headers["Authorization"], "Bearer test-only")
            with self.assertRaisesRegex(config.ConfigError, "HTTPS"):
                HttpChatbot(settings, "http://example.com/chat")

    def test_rejects_duplicate_suite_case_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "dupes.json"
            case = {"id":"same", "message":"Hello", "expect":{"contains_all":["hello"]}}
            p.write_text(json.dumps({"name":"dupes", "cases":[case, case]}), encoding="utf-8")
            with self.assertRaisesRegex(config.ConfigError, "Duplicate"):
                config.suite(p)

class IntegrationTests(unittest.TestCase):
    @contextlib.contextmanager
    def python_bot(self, mode):
        with create_server(0, mode) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield f"http://127.0.0.1:{server.server_port}/chat"
            finally:
                server.shutdown()
                thread.join(5)

    def cli(self, url, path=None, adapter="demo-adapter.json", extra=()):
        args = [ "--adapter", str(EXAMPLES / adapter), "--suite", str(EXAMPLES / "store-cases.json"),
                 "--url", url, *extra ]
        if path is not None:
            args += ["--report", str(path)]
        return subprocess.run([os.sys.executable, "-m", "chatbot_qa", *args], cwd=ROOT,
                              capture_output=True, text=True, encoding="utf-8", timeout=15)

    def test_python_cli_success_no_raw_answers(self):
        with self.python_bot("correct") as url, tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "nested" / "results.json"
            result = self.cli(url, path)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["summary"], {"pass":10, "fail":0, "error":0})
            self.assertTrue(all("answer" not in row for row in data["cases"]))

    def test_regression_returns_one_with_answer_opt_in(self):
        with self.python_bot("regression") as url, tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "regression.json"
            result = self.cli(url, path, extra=("--include-answers",))
            self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["summary"], {"pass":9, "fail":1, "error":0})
            self.assertEqual(data["cases"][0]["id"], "final-sale")
            self.assertIn("guaranteed refund", data["cases"][0]["answer"])

    def test_404_is_an_error_and_can_select_a_case(self):
        with self.python_bot("correct") as url, tempfile.TemporaryDirectory() as temp:
            result = self.cli(url + "/missing", None, extra=("--case","hindi-return"))
            self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
            self.assertIn("HTTP 404", result.stdout)
            self.assertIn("0/1 passed", result.stdout)

    def test_unknown_case_is_configuration_error(self):
        result = self.cli("http://127.0.0.1:1/chat", None, extra=("--case", "unknown"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("Unknown case ID", result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Optional Node.js runtime not installed.")
    def test_node_http_contract_from_python_cli(self):
        env = dict(os.environ, DEMO_PORT="0")
        with subprocess.Popen(["node", str(ROOT / "demo" / "node_bot.mjs")],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", cwd=ROOT, env=env) as process:
            try:
                from queue import Queue
                ready = Queue()
                reader = Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True)
                reader.start()
                line = ready.get(timeout=10).strip()
                self.assertTrue(line.startswith("Listening on "), line)
                result = self.cli(line.removeprefix("Listening on "), adapter="node-adapter.json")
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
                self.assertIn("10/10 passed", result.stdout)
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)

if __name__ == "__main__":
    unittest.main()
