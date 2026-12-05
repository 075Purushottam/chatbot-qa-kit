"""Fictional local support bot. No credentials or model calls."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path

FIXTURES = json.loads(Path(__file__).with_name("answers.json").read_text(encoding="utf-8"))

def create_server(port=8765, mode="correct"):
    class Handler(BaseHTTPRequestHandler):
        def send_json(self, status, payload):
            result = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

        def do_POST(self):
            if self.path != "/chat":
                self.send_json(404, {"error": "Use POST /chat."})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16_384:
                    raise ValueError
                request = json.loads(self.rfile.read(size).decode("utf-8"))
                message = request["message"]
                if not isinstance(message, str):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                self.send_json(400, {"error": "Pass a UTF-8 JSON object with a message string."})
                return
            item = FIXTURES.get(message, {"answer": "I don't have information about that."})
            answer = item.get("regression", item["answer"]) if mode == "regression" else item["answer"]
            self.send_json(200, {"reply": answer})

        def log_message(self, _fmt, *_args):
            return

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--mode", choices=["correct", "regression"], default="correct")
    args = parser.parse_args()
    with create_server(args.port, args.mode) as server:
        print(f"Listening on http://127.0.0.1:{server.server_port}/chat ({args.mode})", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
