"""The ask command, with a fake model in place of OpenAI."""

import json
from pathlib import Path

import pytest

from research_assistant.answering import ask
from research_assistant.answering.llm import Completion, LlmError
from research_assistant.answering.question_answering import INSTRUCTIONS

GOLDEN = Path(__file__).resolve().parents[1] / "golden"   # real ingest output of pdfs/
QUESTION = "How many modules were inspected?"


@pytest.fixture
def model_replies(monkeypatch):
    """model_replies(claims or an exception): what the model will do. Returns the list of prompts sent."""

    def _set(reply) -> list[str]:
        prompts: list[str] = []

        class FakeClient:
            def complete_json(self, instructions, prompt, schema):
                prompts.append(prompt)
                if isinstance(reply, Exception):
                    raise reply
                return Completion({"claims": reply}, input_tokens=2000, output_tokens=100)

        monkeypatch.setattr(ask, "OpenAIClient", FakeClient)
        return prompts

    return _set


def test_shows_claims_with_the_pages_own_words_sources_and_the_cost(model_replies, capsys):
    model_replies([{"text": "32 modules were inspected.", "source": 1, "quote": "Modules\ninspected 32"}])

    assert ask.main([str(GOLDEN), QUESTION]) == 0

    assert capsys.readouterr().out == (
        "Quotes found on the cited pages. Check that they support the statements.\n"
        "\n"
        "- 32 modules were inspected.\n"
        '    "Modules inspected 32"\n'
        "    01_text_manual.pdf, page 1 (label 1)\n"
        "\n"
        "gpt-6-luna: 2000 input + 100 output tokens, about $0.00025\n")


def test_shows_the_whole_line_around_a_short_quote(model_replies, capsys):
    model_replies([{"text": "32 modules were inspected.", "source": 1, "quote": "32"}])
    ask.main([str(GOLDEN), QUESTION])
    assert '    "Modules inspected 32"\n' in capsys.readouterr().out


def test_a_claim_with_a_false_quote_is_removed_and_counted(model_replies, capsys):
    model_replies([{"text": "32 modules were inspected.", "source": 1, "quote": "Modules inspected 32"},
                   {"text": "64 modules were replaced.", "source": 1, "quote": "Modules replaced 64"}])

    assert ask.main([str(GOLDEN), QUESTION]) == 0

    out = capsys.readouterr().out
    assert "- 32 modules were inspected.\n" in out
    assert "64" not in out   # neither the statement nor its quote
    assert "\nStatements removed because their quote could not be confirmed: 1\n" in out


def test_if_every_quote_is_false_it_says_so_instead_of_no_answer(model_replies, capsys):
    model_replies([{"text": "64 modules were replaced.", "source": 1, "quote": "Modules replaced 64"}])
    assert ask.main([str(GOLDEN), QUESTION]) == 0
    assert capsys.readouterr().out == (
        "No answer is shown: the model's quotes could not be confirmed in the cited passages.\n"
        "\n"
        "gpt-6-luna: 2000 input + 100 output tokens, about $0.00025\n")


def test_the_model_gets_at_most_top_k_passages(model_replies):
    prompts = model_replies([])
    ask.main([str(GOLDEN), "document"])
    ask.main([str(GOLDEN), "document", "--top-k", "2"])
    assert [prompt.count("<passage ") for prompt in prompts] == [5, 2]


def test_says_when_the_passages_do_not_answer(model_replies, capsys):
    model_replies([])
    assert ask.main([str(GOLDEN), "What is the battery capacity?"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("The passages that search found do not answer this question.\n")
    assert "Quotes found" not in out and "removed" not in out   # there were no quotes
    assert "about $0.00025" in out   # but the call was paid for


def test_without_a_matching_passage_no_model_and_no_key_are_needed(monkeypatch, capsys):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert ask.main([str(GOLDEN), "What is the warranty period?"]) == 0
    assert capsys.readouterr().out == "No passage in the documents shares a search term with this question.\n"


def test_a_failed_call_is_an_error_not_an_answer(model_replies, capsys):
    model_replies(LlmError("OpenAI did not reply."))
    assert ask.main([str(GOLDEN), QUESTION]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "OpenAI did not reply.\n"


def test_a_missing_key_exits_1(monkeypatch, capsys):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert ask.main([str(GOLDEN), QUESTION]) == 1
    assert "OPENAI_API_KEY is not set" in capsys.readouterr().err


def test_unreadable_corpus_exits_1(tmp_path, capsys):
    assert ask.main([str(tmp_path), QUESTION]) == 1
    assert "Run ingest first" in capsys.readouterr().err


def test_invalid_top_k_is_a_usage_error():
    with pytest.raises(SystemExit) as info:
        ask.main([str(GOLDEN), QUESTION, "--top-k", "0"])
    assert info.value.code == 2


# ---- --show-prompt -----------------------------------------------------------------------

@pytest.fixture
def no_client(monkeypatch):
    """Creating a client fails the test, so calling OpenAI is impossible."""
    monkeypatch.setattr(ask, "OpenAIClient", lambda: pytest.fail("show-prompt created an API client"))


def sections(out: str) -> dict[str, str]:
    """{"Instructions": ..., "Input": ..., "Response schema": ..., "Settings": ...}"""
    parts = out.removesuffix("\n").split("=== ")[1:]
    return {title: body.removesuffix("\n\n") for title, body in (part.split(" ===\n", 1) for part in parts)}


def test_show_prompt_displays_every_part_of_the_request(no_client, capsys):
    assert ask.main([str(GOLDEN), QUESTION, "--show-prompt"]) == 0

    out = capsys.readouterr().out
    shown = sections(out)
    assert out.startswith("NOT SENT")
    assert list(shown) == ["Instructions", "Input", "Response schema", "Settings"]
    assert shown["Instructions"] == INSTRUCTIONS
    assert shown["Input"].startswith('<passage number="1">\n')
    assert "Modules inspected 32" in shown["Input"]
    assert shown["Input"].endswith(f"</passage>\n\nQuestion: {QUESTION}")

    response_format = json.loads(shown["Response schema"])
    assert response_format["strict"] is True
    claim = response_format["schema"]["properties"]["claims"]["items"]
    assert claim["required"] == ["text", "source", "quote"]
    assert claim["properties"]["source"]["enum"] == [1, 2]   # this question finds two passages

    assert json.loads(shown["Settings"]) == {
        "model": "gpt-6-luna", "reasoning": {"effort": "none"}, "max_output_tokens": 800,
        "truncation": "disabled", "store": False}


def test_show_prompt_displays_the_same_prompt_that_ask_sends(model_replies, capsys):
    prompts = model_replies([])
    ask.main([str(GOLDEN), "document", "--top-k", "3"])
    capsys.readouterr()

    ask.main([str(GOLDEN), "document", "--top-k", "3", "--show-prompt"])

    assert [sections(capsys.readouterr().out)["Input"]] == prompts   # one prompt: only ask sent it


def test_show_prompt_needs_no_key(no_client, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert ask.main([str(GOLDEN), QUESTION, "--show-prompt"]) == 0


def test_show_prompt_never_displays_the_key(no_client, monkeypatch, capsys):
    monkeypatch.setenv("OPENAI_API_KEY", "fake-secret-key")
    ask.main([str(GOLDEN), QUESTION, "--show-prompt"])
    captured = capsys.readouterr()
    assert "fake-secret-key" not in captured.out + captured.err


def test_show_prompt_without_a_matching_passage_has_nothing_to_show(no_client, capsys):
    assert ask.main([str(GOLDEN), "What is the warranty period?", "--show-prompt"]) == 0
    assert capsys.readouterr().out == "No passage in the documents shares a search term with this question.\n"
