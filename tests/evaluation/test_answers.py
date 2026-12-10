"""Answer runs, with a fake model: what is sent, what is saved, and the cost limit."""

import json

import pytest

from research_assistant.answering.llm import Completion, LlmError
from research_assistant.answering.openai_client import cost_in_dollars
from research_assistant.evaluation import answers
from research_assistant.evaluation.answers import ask_all, find_passages, highest_cost, load_run
from research_assistant.evaluation.dataset import DatasetError, load_dataset

NINE_HOURS = {"text": "It runs for nine hours.", "source": 1, "quote": "The pump runs for nine hours."}


class FakeLlm:
    """Gives the scripted claims (or raises the scripted error) in order, then no claims."""

    def __init__(self, *script) -> None:
        self.script = list(script)
        self.sent: list[str] = []

    def complete_json(self, instructions, prompt, schema):
        self.sent.append(instructions + prompt + json.dumps(schema))
        reply = self.script.pop(0) if self.script else []
        if isinstance(reply, BaseException):
            raise reply
        return Completion({"claims": reply}, input_tokens=1000, output_tokens=100)


@pytest.fixture
def run(monkeypatch, write_dataset, truth, data_folder, tmp_path):
    """run(llm, *options) -> (exit code, saved run files)."""
    def _run(llm, *options):
        monkeypatch.setattr(answers, "OpenAIClient", lambda: llm or pytest.fail("created a client"))
        code = answers.main([str(write_dataset(truth)), str(data_folder), *options])
        return code, sorted((tmp_path / "runs").glob("*.json"))
    return _run


def test_without_send_it_only_estimates(run, capsys):
    code, files = run(None)
    assert (code, files) == (0, [])
    out = capsys.readouterr().out
    assert out.startswith("3 calls, about ")
    assert "Nothing was sent." in out


def test_a_run_is_saved_with_the_replies_and_what_influenced_them(run, capsys):
    code, [path] = run(FakeLlm([NINE_HOURS]), "--send")

    assert code == 0
    conditions, replies = load_run(path)
    assert [(r.question_id, len(r.answer.claims), r.error) for r in replies] == [
        ("P-1", 1, None), ("P-2", 0, None), ("P-3", 0, None)]
    claim = replies[0].answer.claims[0]
    assert (claim.quote, claim.chunk) == ("The pump runs for nine hours.", replies[0].passages[0])
    assert conditions["retrieval"] == {"max_words": 250, "overlap_lines": 1, "k1": 1.5, "b": 0.75, "top_k": 5}
    assert conditions["request"]["model"] == "gpt-6-luna"
    assert "only the numbered passages" in conditions["request"]["instructions"]
    assert conditions["doc_ids"] == ["doc-pump", "doc-tank"]
    assert "3000 input + 300 output tokens, about $0.0004" in capsys.readouterr().out


def test_the_ground_truth_is_never_sent(run, truth):
    llm = FakeLlm()
    run(llm, "--send")
    assert len(llm.sent) == 3
    for answer in truth["answers"]:
        assert not any(answer["expected_answer"] in sent or answer["flags"][0] in sent or answer["id"] in sent
                       for sent in llm.sent)


def test_a_failed_call_is_recorded_and_the_others_continue(run):
    code, [path] = run(FakeLlm([NINE_HOURS], LlmError("OpenAI did not reply.")), "--send")
    _, replies = load_run(path)
    assert code == 1
    assert [(r.error, r.answer is None) for r in replies] == [
        (None, False), ("OpenAI did not reply.", True), (None, False)]


def test_replies_are_saved_even_if_the_run_is_interrupted(run, tmp_path):
    with pytest.raises(KeyboardInterrupt):
        run(FakeLlm([NINE_HOURS], KeyboardInterrupt()), "--send")
    [path] = (tmp_path / "runs").glob("*.json")
    assert [r.question_id for r in load_run(path)[1]] == ["P-1"]


def test_it_stops_before_the_cost_limit(run, capsys):
    llm = FakeLlm()
    code, [path] = run(llm, "--send", "--max-cost", "0.0006")   # a call may cost 0.0004 + its input
    assert code == 1
    assert len(llm.sent) == len(load_run(path)[1]) == 2
    assert "Stopped at --max-cost: 1 questions were not asked." in capsys.readouterr().out


def test_a_failed_call_counts_towards_the_limit_as_if_it_was_billed(corpus, truth, write_dataset):
    work = find_passages(load_dataset(write_dataset(truth), corpus).questions, corpus)
    one_reply = cost_in_dollars(0, 800)
    assert len(list(ask_all(work, FakeLlm(LlmError("cut off")), max_cost=2 * one_reply))) == 1


def test_a_question_that_finds_nothing_needs_no_call(corpus, truth, write_dataset):
    truth["answers"][2]["question"] = "Warranty?"
    work = find_passages(load_dataset(write_dataset(truth), corpus).questions, corpus)
    llm = FakeLlm()
    replies = list(ask_all(work, llm, max_cost=1))
    assert len(llm.sent) == 2
    assert highest_cost(*work[2]) == (0, 0)
    assert (replies[2].passages, replies[2].answer.claims, replies[2].answer.input_tokens) == ((), (), 0)


@pytest.mark.parametrize("content", [None, "{", "[]", '{"conditions": {}}', '{"conditions": {}, "replies": [{}]}'])
def test_a_file_that_is_not_a_run_is_refused(tmp_path, content):
    path = tmp_path / "run.json"
    if content is not None:
        path.write_text(content)
    with pytest.raises(DatasetError, match="can't be read as a saved run"):
        load_run(path)
