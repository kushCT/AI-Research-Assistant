"""What the rest of the code knows about a language model, whichever provider is behind it."""

from dataclasses import dataclass
from typing import Protocol


class LlmError(Exception):
    """The model gave no usable reply. The message is written for the user."""


@dataclass(frozen=True)
class Completion:
    data: dict           # the reply, parsed from JSON
    input_tokens: int    # what the provider bills for: prompt ...
    output_tokens: int   # ... and reply


class LlmClient(Protocol):
    """OpenAIClient has this method, and so does the fake model in the tests."""

    def complete_json(self, instructions: str, prompt: str, schema: dict) -> Completion:
        """A reply that fits the JSON schema. Raises LlmError on any failure."""
        ...
