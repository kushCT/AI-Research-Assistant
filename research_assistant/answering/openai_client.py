"""Send one prompt to OpenAI and get JSON back (Feature 4).

The only module that imports openai, so the provider can be swapped. It knows nothing about
PDFs, chunks or claims.

Every failure raises LlmError. A failure must never look like an empty answer, or an outage
would be reported to the user as "not in your documents".
"""

import json
import os

import openai

from research_assistant.answering.llm import Completion, LlmError

DEFAULT_MODEL = "gpt-6-luna"
INPUT_PRICE, OUTPUT_PRICE = 0.10, 0.50   # dollars per million tokens of DEFAULT_MODEL, 2026-12-10
DEFAULT_TIMEOUT = 30.0    # seconds per attempt; the package's own default is 10 minutes
MAX_RETRIES = 2           # only for temporary failures; the package waits longer each time
MAX_OUTPUT_TOKENS = 800   # limits the cost of one reply


def cost_in_dollars(input_tokens: int, output_tokens: int) -> float:
    """Estimate for DEFAULT_MODEL. OpenAI's bill is what counts: prices change."""
    return (input_tokens * INPUT_PRICE + output_tokens * OUTPUT_PRICE) / 1_000_000


def build_request(instructions: str, prompt: str, schema: dict, model: str = DEFAULT_MODEL) -> dict:
    """Everything sent to OpenAI except the API key, which the package adds as an HTTP header."""
    return {
        "model": model,
        "instructions": instructions,
        "input": prompt,
        "text": {"format": {"type": "json_schema", "name": "reply", "schema": schema, "strict": True}},
        "reasoning": {"effort": "none"},   # on by default, and billed as output
        "max_output_tokens": MAX_OUTPUT_TOKENS,
        "truncation": "disabled",          # a prompt that is too long fails instead of losing its start
        "store": False,                    # by default OpenAI keeps replies for at least 30 days
    }


class OpenAIClient:
    """Reads the key from the OPENAI_API_KEY environment variable, never from code."""

    def __init__(self, model: str = DEFAULT_MODEL, timeout: float = DEFAULT_TIMEOUT) -> None:
        if not os.environ.get("OPENAI_API_KEY"):
            raise LlmError("OPENAI_API_KEY is not set. Add it to your shell profile and open a new terminal.")
        self._model = model
        self._timeout = timeout
        self._client = openai.OpenAI(timeout=timeout, max_retries=MAX_RETRIES)

    def complete_json(self, instructions: str, prompt: str, schema: dict) -> Completion:
        """Ask for a reply that fits a JSON schema.

        OpenAI enforces the schema, which controls the reply's shape, not whether it is true.
        """
        try:
            response = self._client.responses.create(
                **build_request(instructions, prompt, schema, self._model))
        except openai.OpenAIError as e:
            raise LlmError(self._describe(e)) from e
        return Completion(_parse(response), response.usage.input_tokens, response.usage.output_tokens)

    def _describe(self, error: openai.OpenAIError) -> str:
        match error:
            case openai.APITimeoutError():      # a kind of APIConnectionError, so it must come first
                return f"OpenAI did not reply within {self._timeout:g} seconds."
            case openai.APIConnectionError():
                return "Could not connect to OpenAI. Check your internet connection."
            case openai.AuthenticationError():  # OpenAI's own message repeats part of the key
                return "OpenAI rejected the API key. Check OPENAI_API_KEY."
            case openai.NotFoundError():
                return f"The model {self._model} is not available to this API key."
            case openai.RateLimitError(code="insufficient_quota"):
                return "The OpenAI account has no API credit left. Check its billing page."
            case openai.RateLimitError():
                return "OpenAI's rate limit was reached. Wait a moment and try again."
            case openai.APIStatusError():
                return f"OpenAI returned an error (HTTP {error.status_code}): {error.message}"
            case _:
                return f"The request to OpenAI failed: {error}"


def _parse(response) -> dict:
    """The reply's JSON object. A reply can arrive successfully and still be unusable."""
    if response.status == "incomplete":
        raise LlmError(f"The model's reply is incomplete ({response.incomplete_details.reason}).")
    if response.status != "completed":
        detail = response.error.message if response.error else "no details"
        raise LlmError(f"The model's reply has status {response.status}: {detail}")
    for item in response.output:
        for part in item.content if item.type == "message" else []:
            if part.type == "refusal":
                raise LlmError(f"The model refused to answer: {part.refusal}")
    try:
        data = json.loads(response.output_text)
    except json.JSONDecodeError as e:
        raise LlmError("The model's reply is not valid JSON.") from e
    if not isinstance(data, dict):
        raise LlmError("The model's reply is not a JSON object.")
    return data
