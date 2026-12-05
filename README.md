# Chatbot QA Kit

**Catch broken chatbot answers before you ship.** Run the same functional tests against a chatbot built in Python, Node.js, Java, .NET, Go, or any other stack, without importing its code. The runner talks to the bot over HTTP.

The first example covers **returns, refunds, damaged orders, and escalation** for a fictional store. The runner is not limited to retail: replace the test data with your own policy and expectations.

**What you need:** Python 3.10+ on the machine running the tests, or a CI runner with Python. No pip dependencies, API key, container, Node installation, or paid AI service for the default demo. Node.js is only needed for the optional second demo. The bot itself doesn't need Python.

## 1. Install and run in five minutes

Download the ZIP and extract it, or clone this repo if you're reading it on GitHub. Open a terminal in the folder that contains this README.

Check Python:

```text
Windows PowerShell: py -3 --version
macOS or Linux:      python3 --version
```

If necessary, install [Python](https://www.python.org/downloads/). All commands below use `python`; if that is not your Python 3 command, replace it with `py -3` on Windows or `python3` on macOS/Linux. No installation inside the repo is required.

**Terminal 1: start the included Python demo chatbot.**

```sh
python -m demo.python_bot
```

Wait for `Listening on http://127.0.0.1:8765/chat (correct)`. Leave it running.

**Terminal 2: test it.**

```sh
python -m chatbot_qa --adapter examples/demo-adapter.json --suite examples/store-cases.json --report reports/demo.json
```

Expected console result:

```text
PASS  final-sale
...
PASS  hindi-return

Fictional store support QA: 10/10 passed; 0 failed; 0 errors.
Report: reports/demo.json
```

Open `reports/demo.json` for per-check results and timing. No prompts or raw chatbot replies are saved by default. Use `Ctrl+C` in Terminal 1 to stop the demo.

### See a real failure in the report

Stop the demo and restart it with an intentionally incorrect **fictional** returns policy reply:

```sh
python -m demo.python_bot --mode regression
```

Rerun from Terminal 2:

```sh
python -m chatbot_qa --adapter examples/demo-adapter.json --suite examples/store-cases.json --report reports/regression.json
```

Expected: `FAIL  final-sale (contains_all, not_contains)`, **9/10 passed**, and process exit code **1**. The broken bot promises a refund for a final-sale item. Fixing the response, not adjusting the test, is the point of the demo.

### Prove the chatbot does not need Python

If [Node.js](https://nodejs.org/) 22+ is installed, start this optional demo in another terminal. No npm install is required.

```sh
node demo/node_bot.mjs
```

Run the **same suite and same test runner**, with a different adapter:

```sh
python -m chatbot_qa --adapter examples/node-adapter.json --suite examples/store-cases.json --report reports/node.json
```

Expected: **10/10 passed**. The Node bot accepts `input.text` and answers at `output[0].text`. The Python bot uses `message` and `reply`. The test cases don't change.

## 2. Connect your own chatbot

Pick a **staging API** that accepts one JSON HTTP POST and returns one complete UTF-8 response. Use only systems you own or are authorized to test. Use a sandbox account or disable action-taking tools: a chat endpoint can create orders, send messages, or do other work even when called by a test suite.

Copy `examples/chat-completions-adapter.json` to `my-bot.local.json`, or start with this example. Adjust its URL, request body, and response path to match the API you already use:

```json
{
  "url": "https://your-staging-host.example/api/chat",
  "timeout_seconds": 15,
  "headers": {
    "Authorization": "Bearer ${BOT_API_TOKEN}"
  },
  "body": {
    "message": "${message}",
    "request_id": "${case_id}",
    "stream": false
  },
  "response": {
    "format": "json",
    "path": ["data", "answer"]
  }
}
```

- **URL:** A final URL, not a redirect. HTTPS is required except for local loopback. No embedded username/password. Put credentials in headers, not a URL.
- **Headers:** Optional. Each `${NAME}` reads an environment variable when the runner starts. For API-key headers, use e.g. `"X-API-Key": "${MY_API_KEY}"`. Remove the `headers` field if you do not need it.
- **Body:** Always a JSON object. `${message}` inserts the test's input and is required. `${case_id}` is optional. They can be nested in values; JSON encoding happens after substitution, so quotes and non-English text remain valid. Remove sample keys that your API does not accept.
- **Response:** `["data", "answer"]` extracts the string from `{"data":{"answer":"..."}}`. Add numeric array indexes as numbers, e.g. `["choices",0,"message","content"]` for a Chat Completions-style endpoint. Use `[]` for a JSON reply that is itself a string. For a plain-text response use `{"format":"text"}` without a path.
- **Timeout:** Optional, 15 seconds by default. It is the network timeout, not a guaranteed whole-suite deadline. Each case makes one request; failed requests are not retried.

Set your token only if the adapter needs it. These placeholders are for illustration; CI should read secrets from its protected secret store.

```powershell
# Windows PowerShell
$env:BOT_API_TOKEN = 'replace-with-your-staging-token'
```

```sh
# macOS or Linux
export BOT_API_TOKEN='replace-with-your-staging-token'
```

Run one case first to confirm the request and reply mapping, then run the full suite. Use a suite containing expectations that apply to your bot; the included store policies aren't universal.

```sh
python -m chatbot_qa --adapter my-bot.local.json --suite examples/store-cases.json --case final-sale --report reports/first-check.json
python -m chatbot_qa --adapter my-bot.local.json --suite my-cases.json --report reports/staging.json
```

## 3. Write test cases for any domain or conversation language

The suite is UTF-8 JSON. Put a policy question, an answer expectation, and a unique case ID in each test. The runner supports Unicode and doesn't translate or decide semantic equivalence. Put the expected phrases in the language your chatbot is meant to respond in. The included suite has English cases and one Hindi case; your own suite can use any Unicode text.

```json
{
  "name": "Library assistant",
  "cases": [
    {
      "id": "late-return-hindi",
      "description": "Explain what to do when a book is overdue.",
      "message": "किताब लौटाने की तारीख निकल गई। मुझे क्या करना चाहिए?",
      "expect": {
        "contains_all": ["किताब लौटाएँ"],
        "contains_any": ["लाइब्रेरी", "पुस्तकालय"],
        "not_contains": ["जुर्माना माफ कर दिया"],
        "max_latency_ms": 3000
      }
    }
  ]
}
```

| Check | Pass condition |
|---|---|
| `contains_all` | Every listed phrase occurs in the reply. |
| `contains_any` | At least one occurs. Useful for acceptable wording variations. |
| `not_contains` | None occurs. Useful for a promise the bot should never make. |
| `max_latency_ms` | Observed request-to-extracted-reply time is no more than this value. |

Matching normalizes Unicode, letter case and whitespace, then does a substring check. **A pass is not proof of correctness**: negation, punctuation, paraphrases and ambiguous wording can fool phrase checks. Prefer specific phrases, test negative and unknown cases, and manually review critical policy answers. For a nondeterministic bot, stabilize the staging configuration when possible and repeat important suites before relying on them as a release gate.

## 4. Run, inspect and troubleshoot

- **Run a subset:** Repeat `--case` for each ID. The suite's original order is preserved.
- **One-off endpoint override:** `--url https://your-staging-host.example/api/chat`. Overrides the URL only, not the payload or response mapping.
- **Report:** `--report reports/result.json` adds a versioned JSON file. A failed phrase check lists the 1-based matching and nonmatching positions in that check's phrase list, so you can compare it back to your suite.
- **Debug a reply:** Add `--include-answers` with `--report` only when necessary. Replies can contain personal data or confidential material; review before sharing and keep raw reports out of Git.
- **Exit codes:** `0` all cases pass; `1` at least one assertion failed or a request/response error occurred; `2` invalid arguments or configuration.
- **HTTP 401/403:** Check staging credentials and endpoint permissions. **404:** Check the exact path and that it accepts POST. **HTTP 3xx:** Configure the final endpoint instead of following a redirect.
- **Bad JSON or missing path:** Compare the real shape with the adapter. For a text endpoint, explicitly select the text format.
- **Port already in use:** Start the Python demo with `--port 8770` and use `--url http://127.0.0.1:8770/chat` for that run.
- **Suite passes locally but not in CI:** Make sure the runner can reach staging, relevant secrets are available, and time budgets account for CI networking. The built-in transport uses direct connections, not system proxies.

## 5. Verify the repo and run it in CI

Run the included tests locally:

```sh
python -m unittest discover -s tests -v
```

The tests exercise configuration, Unicode, reply extraction, error codes, the good and broken demo replies, and the optional Node endpoint. The [included GitHub Actions workflow](.github/workflows/test.yml) runs this suite against local demo instances on Windows, macOS and Linux; it does not call your production bots. To check a staging bot in your own CI, run the same CLI command from section 2 on a trusted job, with secrets kept in the CI secret store. Do not expose staging credentials to untrusted fork pull requests.

## Repo layout

```text
chatbot_qa/               CLI, config validation, HTTP transport, assertions
demo/                     Python and Node mock bots and synthetic responses
examples/                 Three adapters, fictional policy, 10-case QA suite
tests/                    Unit and black-box CLI tests
.github/workflows/        Repeatable CI configuration
```

## What version 1 does not cover

- WebSocket, server-sent-event, NDJSON streams, browser-only chat widgets, or asynchronous polling.
- Multi-turn sessions, attachments, audio, images, or direct SDK calls.
- Semantic grading or automated testing of real order mutations.
- Built-in vendor-specific authentication flows. Static HTTP auth headers work; implement OAuth refresh or request signing in an adapter you control if needed.

For a browser-only or streaming bot, provide a small server-side bridge in **whatever language your team uses**. The bridge accepts a single JSON POST, calls your bot as an authorized client, collects the complete reply, and returns an object such as `{"answer":"..."}`. Point the kit at the bridge and set the response path to `["answer"]`. Don't open production access just to make a test run.

## License

The starter repository is licensed under the [MIT License](LICENSE).
