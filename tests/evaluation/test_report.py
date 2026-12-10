"""Grading and the report: which problems an answer has, who caused them, and the totals."""

import json

import pytest

from research_assistant.answering.question_answering import Answer, Claim
from research_assistant.evaluation import report
from research_assistant.evaluation.answers import Reply, find_passages, save_run
from research_assistant.evaluation.dataset import load_dataset
from research_assistant.evaluation.report import Grade, find_problems, grade_item, match_replies

NINE = ("It runs for nine hours.", "The pump runs for nine hours.")
BLUE = ("The filter is blue.", "The filter is blue.")
INVENTED = ("It costs 10 EUR.", "Price: 10 EUR")
NINE_KEY, BLUE_KEY = f"{NINE[0]} <- {NINE[1]}", f"{BLUE[0]} <- {BLUE[1]}"   # both quotes are whole lines


@pytest.fixture
def make_item(corpus, truth, write_dataset):
    """make_item("P-2", claims, sent=...) -> Item. sent: the documents whose page the model was given."""
    dataset = load_dataset(write_dataset(truth), corpus)
    chunks = {chunk.file_name: chunk for _, found in find_passages(dataset.questions, corpus) for chunk in found}

    def _make(question_id: str, *claims: tuple[str, str], sent=("pump.pdf", "tank.pdf")):
        question = next(q for q in dataset.questions if q.id == question_id)
        passages = tuple(chunks[name] for name in sent)
        made = tuple(Claim(text, quote, next((c for c in passages if quote in c.text), passages[0]))
                     for text, quote in claims)
        [item] = match_replies(dataset, [Reply(question_id, question.text, passages, Answer(made, 1000, 100))])
        return item

    return _make


def graded(*marks: str, complete: bool | None = None, cause: str | None = None) -> Grade:
    return Grade(dict(zip((NINE_KEY, BLUE_KEY), marks)), complete, cause)


# ---- problems and their causes -----------------------------------------------------------

def test_a_supported_complete_answer_has_no_problem(make_item):
    assert find_problems(make_item("P-1", NINE), graded("supported", complete=True)) == {}


@pytest.mark.parametrize("mark", ["unsupported", "false"])
@pytest.mark.parametrize("sent", [("pump.pdf",), ("tank.pdf", "pump.pdf")])
def test_a_bad_claim_is_always_a_generation_problem(make_item, mark, sent):
    assert find_problems(make_item("P-2", NINE, sent=sent), graded(mark, complete=True)) == {
        f"{mark} claim": "generation"}


@pytest.mark.parametrize("question_id, sent, cause", [
    ("P-1", ("pump.pdf",), "generation"),              # its only source was sent
    ("P-1", ("tank.pdf",), "retrieval"),               # ... was not sent
    ("P-2", ("pump.pdf", "tank.pdf"), "generation"),   # both sources were sent
])
def test_no_answer_is_blamed_on_search_only_if_no_source_was_sent(make_item, question_id, sent, cause):
    assert find_problems(make_item(question_id, sent=sent), Grade()) == {"no answer": cause}


def test_an_incomplete_answer_can_have_a_bad_claim_as_well(make_item):
    item = make_item("P-1", BLUE, sent=("tank.pdf",))
    assert find_problems(item, Grade({BLUE_KEY: "unsupported"}, complete=False)) == {
        "unsupported claim": "generation", "incomplete": "retrieval"}


def test_if_only_some_sources_were_sent_a_person_names_the_cause(make_item):
    item = make_item("P-2", sent=("tank.pdf",))
    assert find_problems(item, Grade()) is None
    assert find_problems(item, Grade(cause="generation")) == {"no answer": "generation"}


def test_if_our_check_removed_a_claim_a_person_names_the_cause(make_item):
    item = make_item("P-1", INVENTED, sent=("pump.pdf",))
    assert item.shown.claims == ()
    assert find_problems(item, Grade()) is None
    assert find_problems(item, Grade(cause="verification")) == {"no answer": "verification"}


def test_no_claims_is_correct_for_an_unanswerable_question(make_item):
    assert find_problems(make_item("P-3"), Grade()) == {}
    assert find_problems(make_item("P-3", INVENTED), Grade()) == {}   # removed, so never shown


def test_a_claim_about_an_unanswerable_question_must_be_graded(make_item):
    item = make_item("P-3", NINE)
    assert find_problems(item, Grade()) is None
    assert find_problems(item, graded("supported")) == {}   # a true related fact, not an answer
    assert find_problems(item, graded("false")) == {"false claim": "generation"}


def test_missing_grades_are_never_counted_as_correct(make_item):
    item = make_item("P-2", NINE, BLUE)
    assert find_problems(item, graded("supported", complete=True)) is None      # the second claim
    assert find_problems(item, graded("supported", "supported")) is None        # completeness


def test_the_same_statement_with_another_quote_needs_its_own_grade(make_item):
    item = make_item("P-1", NINE, (NINE[0], "Pump manual"))
    assert find_problems(item, graded("supported", complete=True)) is None


# ---- asking for grades -------------------------------------------------------------------

def test_grading_asks_only_what_is_needed(make_item, capsys):
    def grade(item, *replies):
        result, left = Grade(), list(replies)
        grade_item(item, result, ask=lambda prompt: left.pop(0))
        assert left == []
        return result

    assert grade(make_item("P-1", NINE), "s", "y") == graded("supported", complete=True)
    assert grade(make_item("P-1", NINE), "", "x", " F ", "n") == graded("false", complete=False)   # asks again
    assert grade(make_item("P-3", NINE), "s") == graded("supported")             # nothing to be complete about
    capsys.readouterr()
    assert grade(make_item("P-2", NINE, sent=("pump.pdf",)), "s", "n", "r") == graded(
        "supported", complete=False, cause="retrieval")
    out = capsys.readouterr().out
    assert "EXPECTED: A fan-out brush cleans it, and it is blue." in out and "note: Note on P-2." in out
    assert "  SENT     filter with a fan- out brush.\n  NOT SENT The filter is blue.\n" in out


# ---- the command -------------------------------------------------------------------------

@pytest.fixture
def saved_run(make_item, data_folder, tmp_path):
    """Arguments for the command, for a run with one good, one half-sent and one false answer."""
    items = [make_item("P-1", NINE, INVENTED), make_item("P-2", NINE, sent=("pump.pdf",)), make_item("P-3", BLUE)]
    path = tmp_path / "run.json"
    conditions = {"dataset": "pumps", "started": "2026-12-10T10:00:00+00:00", "request": {"model": "gpt-6-luna"},
                  "commit": "abcdef123456", "uncommitted_changes": False}
    save_run(path, conditions, [item.reply for item in items])
    return [str(tmp_path), str(data_folder), str(path)]


def type_in(monkeypatch, *replies):
    """What the person types; after that, Ctrl-D."""
    left = list(replies)

    def _input(prompt):
        if not left:
            raise EOFError
        return left.pop(0)
    monkeypatch.setattr("builtins.input", _input)


def test_the_report_after_grading(saved_run, monkeypatch, capsys):
    type_in(monkeypatch, "s", "y", "u", "n", "r", "f")
    assert report.main([*saved_run, "--grade"]) == 0
    capsys.readouterr()

    assert report.main(saved_run) == 0   # the grades were saved

    assert capsys.readouterr().out == """
pumps, run of 2026-12-10T10:00:00+00:00, gpt-6-luna, commit abcdef1

  P-1  correct  [sources sent 1/1, 1 claims shown]
  P-2  unsupported claim (generation), incomplete (retrieval)  [sources sent 1/2, 1 claims shown]
  P-3  false claim (generation)  [unanswerable, 1 claims shown]

ANSWERS
  Correct and complete: 1 of 2 graded (2 answerable)
  Unanswerable, correctly no claims: 0 of 1
  Claims: 1 supported, 1 unsupported, 1 false (of 3 graded)
  Questions with each problem: false claim (generation): 1, incomplete (retrieval): 1, unsupported claim (generation): 1

CITATIONS (a page that is not listed can still be right: see whether its claim is supported)
  Quotes found on the cited page: 3 of 4; the others were removed
  Citations to a listed document and page: 2 of 2
  Listed pages that were cited: 2 of 3

USAGE
  3000 input + 300 output tokens, about $0.0004
"""


def test_grading_can_be_stopped_and_continued(saved_run, monkeypatch, capsys):
    type_in(monkeypatch, "s", "y", "u")   # stops in the middle of P-2
    report.main([*saved_run, "--grade"])
    out = capsys.readouterr().out
    assert "Stopped." in out
    assert "P-1  correct" in out and "P-2  not graded yet" in out and "P-3  not graded yet" in out
    assert "Correct and complete: 1 of 1 graded (2 answerable)" in out
    assert "(of 1 graded)" in out   # the half-finished P-2 is not counted

    type_in(monkeypatch, "u", "n", "r", "f")   # P-2 from its start, then P-3
    report.main([*saved_run, "--grade"])
    assert "not graded yet" not in capsys.readouterr().out


def test_failed_and_unasked_questions_are_shown_and_not_scored(make_item):
    item = make_item("P-1", NINE)
    failed = Reply("P-2", "Tell me about the filter brush", (), None, "OpenAI did not reply.")
    text = report.describe([item], {"P-1": graded("supported", complete=True)}, [item.reply, failed], total=3)
    assert "P-2  FAILED CALL: OpenAI did not reply." in text
    assert "1 questions were not asked" in text
    assert "Correct and complete: 1 of 1 graded (1 answerable)" in text


def test_a_run_made_with_other_questions_is_refused(saved_run, truth, write_dataset, capsys):
    truth["answers"][0]["question"] = "How long does the pump live?"
    write_dataset(truth)
    assert report.main(saved_run) == 1
    assert "P-1: the run was made with a different question." in capsys.readouterr().err


def test_unreadable_grades_are_refused_instead_of_overwritten(saved_run, tmp_path, capsys):
    (tmp_path / "run.grades.json").write_text(json.dumps({"P-1": {"unknown": 1}}))
    assert report.main([*saved_run, "--grade"]) == 1
    assert "can't be read as grades" in capsys.readouterr().err
