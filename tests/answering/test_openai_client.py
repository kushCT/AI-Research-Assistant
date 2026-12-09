"""OpenAIClient, using the real openai package against a fake server on this machine.

No test can reach OpenAI: the package is pointed at the fake server, with a fake key.
"""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from research_assistant.answering.llm import LlmError
from research_assistant.answering.openai_client import OpenAIClient

SCHEMA = {"type": "object", "properties": {"city": {"type": "string"}},
          "required": ["city"], "additionalProperties": False}


class FakeOpenAI:
    """Sends the queued replies in order (the last one repeats) and records every request."""

    def __init__(self) -> None:
        self.replies: list[tuple[int, dict]] = []
        self.requests: list[dict] = []
        self.delay = 0.0

    def handle(self, path: str, body: dict) -> tuple[int, dict]:
        self.requests.append({"path": path, **body})
        time.sleep(self.delay)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


@pytest.fixture
def fake_openai(monkeypatch):
    fake = FakeOpenAI()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            status, reply = fake.handle(self.path, body)
            data = json.dumps(reply).encode()
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("retry-after-ms", "1")   # retry at once, to keep tests fast
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                pass   # the client gave up waiting (the timeout test)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)   # port 0: any free port
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()   # fast shutdown
    monkeypatch.setenv("OPENAI_API_KEY", "fake-key")
    monkeypatch.setenv("OPENAI_BASE_URL", f"http://127.0.0.1:{server.server_port}/v1")
    yield fake
    server.shutdown()
    server.server_close()


def reply(*content: dict, status: str = "completed", **fields) -> tuple[int, dict]:
    """A successful HTTP response, in the shape of OpenAI's Responses API."""
    return 200, {
        "id": "resp_1", "object": "response", "created_at": 0, "model": "gpt-6-luna", "status": status,
        "output": [{"id": "msg_1", "type": "message", "role": "assistant", "status": status,
                    "content": list(content)}],
        "usage": {"input_tokens": 120, "output_tokens": 7, "total_tokens": 127,
                  "input_tokens_details": {"cached_tokens": 0},
                  "output_tokens_details": {"reasoning_tokens": 0}},
        **fields}


def text(value: str) -> dict:
    return {"type": "output_text", "text": value, "annotations": []}


def error(status: int, message: str = "details", code: str | None = None) -> tuple[int, dict]:
    return status, {"error": {"message": message, "type": "error", "code": code, "param": None}}


def ask(**settings):
    return OpenAIClient(**settings).complete_json("Be brief.", "Capital of France?", SCHEMA)


# ---- a normal reply ----------------------------------------------------------------------

def test_returns_the_parsed_json_and_the_tokens_used(fake_openai):
    fake_openai.replies = [reply(text('{"city": "Paris"}'))]

    result = ask()

    assert result.data == {"city": "Paris"}
    assert (result.input_tokens, result.output_tokens) == (120, 7)


def test_sends_the_prompt_and_every_setting_that_limits_cost_or_storage(fake_openai):
    fake_openai.replies = [reply(text("{}"))]
    ask()

    assert fake_openai.requests == [{
        "path": "/v1/responses",
        "model": "gpt-6-luna",
        "instructions": "Be brief.",
        "input": "Capital of France?",
        "text": {"format": {"type": "json_schema", "name": "reply", "schema": SCHEMA, "strict": True}},
        "reasoning": {"effort": "none"},
        "max_output_tokens": 800,
        "truncation": "disabled",
        "store": False,
    }]


# ---- replies that can't be used ----------------------------------------------------------

@pytest.mark.parametrize("bad_reply, message", [
    (reply(text('{"city": "Par'), status="incomplete", incomplete_details={"reason": "max_output_tokens"}),
     "incomplete.*max_output_tokens"),
    (reply(text(""), status="incomplete", incomplete_details={"reason": "content_filter"}),
     "incomplete.*content_filter"),
    (reply(status="failed", error={"code": "server_error", "message": "it broke"}), "failed.*it broke"),
    (reply({"type": "refusal", "refusal": "I can't help with that."}), "refused.*I can't help"),
    (reply(text("Paris")), "not valid JSON"),
    (reply(), "not valid JSON"),
    (reply(text('["Paris"]')), "not a JSON object"),
])
def test_an_unusable_reply_raises(fake_openai, bad_reply, message):
    fake_openai.replies = [bad_reply]
    with pytest.raises(LlmError, match=message):
        ask()
    assert len(fake_openai.requests) == 1   # already paid for; asking again would cost again


# ---- requests that fail ------------------------------------------------------------------

@pytest.mark.parametrize("failure, message", [
    (error(401, "Incorrect API key provided: fak*-key"), "rejected the API key"),
    (error(404, code="model_not_found"), "gpt-6-luna.*not available"),
    (error(400, "Your input exceeds the context window"), "HTTP 400.*exceeds the context window"),
])
def test_a_rejected_request_raises_without_retrying(fake_openai, failure, message):
    fake_openai.replies = [failure]
    with pytest.raises(LlmError, match=message):
        ask()
    assert len(fake_openai.requests) == 1


def test_the_api_key_is_never_in_the_error_message(fake_openai):
    fake_openai.replies = [error(401, "Incorrect API key provided: fak*-key")]
    with pytest.raises(LlmError) as info:
        ask()
    assert "fak" not in str(info.value)


@pytest.mark.parametrize("failure, message", [
    (error(429, code="rate_limit_exceeded"), "rate limit"),
    (error(429, code="insufficient_quota"), "no API credit"),
    (error(503), "HTTP 503"),
])
def test_a_temporary_failure_is_retried_twice_then_raises(fake_openai, failure, message):
    fake_openai.replies = [failure]
    with pytest.raises(LlmError, match=message):
        ask()
    assert len(fake_openai.requests) == 3


def test_a_retry_that_works_returns_the_reply(fake_openai):
    fake_openai.replies = [error(503), reply(text('{"city": "Paris"}'))]
    assert ask().data == {"city": "Paris"}


def test_a_slow_reply_raises(fake_openai):
    fake_openai.replies = [reply(text("{}"))]
    fake_openai.delay = 0.3
    with pytest.raises(LlmError, match="did not reply within 0.05 seconds"):
        ask(timeout=0.05)


def test_no_connection_raises(fake_openai, monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:1/v1")   # nothing listens there
    with pytest.raises(LlmError, match="Could not connect"):
        ask()


@pytest.mark.parametrize("key", [None, ""])
def test_a_missing_key_raises_before_any_request(monkeypatch, key):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    if key is not None:
        monkeypatch.setenv("OPENAI_API_KEY", key)
    with pytest.raises(LlmError, match="OPENAI_API_KEY is not set"):
        OpenAIClient()
