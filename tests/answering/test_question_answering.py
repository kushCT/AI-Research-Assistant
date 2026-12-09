"""answer_question, with a fake model: what is sent, and how the reply becomes claims with sources."""

import pytest

from research_assistant.answering.llm import Completion, LlmError
from research_assistant.answering.question_answering import Answer, Claim, answer_question
from research_assistant.common.models import Chunk


class FakeLlm:
    """Returns a scripted reply, or raises it if it is an exception. Records every call."""

    def __init__(self, reply) -> None:
        self.reply = reply
        self.calls: list[tuple[str, str, dict]] = []

    def complete_json(self, instructions: str, prompt: str, schema: dict) -> Completion:
        self.calls.append((instructions, prompt, schema))
        if isinstance(self.reply, Exception):
            raise self.reply
        return Completion(self.reply, input_tokens=300, output_tokens=40)


def make_chunk(file_name: str, page_number: int, text: str) -> Chunk:
    return Chunk(chunk_id=f"{file_name}:{page_number}:0-{len(text)}", doc_id=file_name, file_name=file_name,
                 page_number=page_number, page_label="iv", start=0, end=len(text), text=text)


MANUAL = make_chunk("manual.pdf", 1, "System capacity 12.4 kW\nModules inspected 32")
REPORT = make_chunk("report.pdf", 7, "Panels are cleaned\ntwice a year.")
CHUNKS = [MANUAL, REPORT]


def claim(text="32 modules were inspected.", source=1, quote="Modules inspected 32") -> dict:
    return {"text": text, "source": source, "quote": quote}


# ---- from reply to answer ----------------------------------------------------------------

def test_each_source_number_becomes_the_chunk_it_stands_for():
    llm = FakeLlm({"claims": [claim("Twice a year.", 2, "cleaned twice a year"), claim()]})

    answer = answer_question("How often, and how many?", CHUNKS, llm)

    assert answer == Answer(
        claims=(Claim("Twice a year.", "cleaned twice a year", REPORT),
                Claim("32 modules were inspected.", "Modules inspected 32", MANUAL)),
        input_tokens=300, output_tokens=40)
    assert (answer.claims[0].chunk.file_name, answer.claims[0].chunk.page_number) == ("report.pdf", 7)


def test_no_claims_means_the_passages_do_not_answer_the_question():
    answer = answer_question("What is the battery capacity?", CHUNKS, FakeLlm({"claims": []}))
    assert answer == Answer(claims=(), input_tokens=300, output_tokens=40)   # it still cost tokens


def test_without_chunks_the_model_is_not_called():
    llm = FakeLlm({"claims": [claim()]})
    assert answer_question("What is the warranty period?", [], llm) == Answer((), 0, 0)
    assert llm.calls == []


# ---- what the model is sent --------------------------------------------------------------

def test_prompt_has_the_numbered_chunks_unchanged_then_the_question():
    llm = FakeLlm({"claims": []})
    answer_question("How many modules?", CHUNKS, llm)

    [(_, prompt, _)] = llm.calls
    assert prompt == (
        '<passage number="1">\nSystem capacity 12.4 kW\nModules inspected 32\n</passage>\n\n'
        '<passage number="2">\nPanels are cleaned\ntwice a year.\n</passage>\n\n'
        "Question: How many modules?")


def test_the_model_never_sees_file_names_or_pages():
    # It can't invent or mix up a source it doesn't know about.
    llm = FakeLlm({"claims": []})
    answer_question("How many modules?", CHUNKS, llm)
    sent = str(llm.calls)
    assert "manual.pdf" not in sent and "report.pdf" not in sent and "iv" not in llm.calls[0][1]


def test_schema_allows_only_the_source_numbers_that_exist():
    llm = FakeLlm({"claims": []})
    answer_question("How many modules?", CHUNKS, llm)

    [(_, _, schema)] = llm.calls
    item = schema["properties"]["claims"]["items"]
    assert item["properties"]["source"] == {"type": "integer", "enum": [1, 2]}
    for part in (schema, item):   # both are required by OpenAI's strict mode
        assert part["required"] == list(part["properties"])
        assert part["additionalProperties"] is False


# ---- replies that break the contract -----------------------------------------------------

@pytest.mark.parametrize("reply", [
    {},
    {"claims": None},
    {"claims": ["32 modules"]},
    {"claims": [{"text": "no quote", "source": 1}]},
    {"claims": [claim(source=0)]},         # would be chunks[-1], the last chunk, without a check
    {"claims": [claim(source=3)]},
    {"claims": [claim(source="1")]},
    {"claims": [claim(source=True)]},      # in Python, True == 1
    {"claims": [claim(quote=None)]},
    {"claims": [claim(quote=" \n")]},      # an empty quote is "in" every text, so it proves nothing
    {"claims": [claim(text="")]},
    {"claims": [claim(), claim(source=9)]},
])
def test_a_reply_that_breaks_the_contract_raises(reply):
    with pytest.raises(LlmError, match="expected format"):
        answer_question("How many modules?", CHUNKS, FakeLlm(reply))


def test_a_failed_call_raises_instead_of_looking_like_no_answer():
    with pytest.raises(LlmError, match="did not reply"):
        answer_question("How many modules?", CHUNKS, FakeLlm(LlmError("OpenAI did not reply.")))
