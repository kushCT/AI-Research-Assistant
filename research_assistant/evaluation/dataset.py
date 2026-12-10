"""Load an evaluation dataset: questions, and where in the PDFs their answers are (Feature 7).

A dataset is a folder with questions.json and ground_truth.json. It is only valid for the exact
PDFs it was written for, so everything is checked against the ingested corpus first: a wrong
dataset would not crash later, it would silently give wrong scores.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from research_assistant.storage.corpus import Corpus


class DatasetError(Exception):
    """The dataset is malformed, or was not written for these PDFs."""


@dataclass(frozen=True)
class Source:
    """Where a supporting quote is: text == page.text[start:end]."""

    doc_id: str
    page_number: int
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Question:
    """No sources means: the documents do not answer it."""

    id: str
    text: str
    sources: tuple[Source, ...]
    expected_answer: str
    notes: tuple[str, ...]   # for whoever grades the answer


@dataclass(frozen=True)
class Dataset:
    name: str
    version: int
    questions: tuple[Question, ...]


def load_dataset(folder: Path, corpus: Corpus) -> Dataset:
    """Raises DatasetError naming the problem."""
    asked = _read_json(folder / "questions.json")
    truth = _read_json(folder / "ground_truth.json")
    try:
        _check_same_questions(asked["questions"], truth["answers"])
        _check_same_documents(truth["documents"], corpus)
        questions = tuple(_question(answer, corpus) for answer in truth["answers"])
        return Dataset(truth["dataset"], truth["version"], questions)
    except (KeyError, TypeError) as e:
        raise DatasetError(f"{folder}: the files do not have the expected format ({e!r}).") from e


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise DatasetError(f"{path} not found.") from e
    except json.JSONDecodeError as e:
        raise DatasetError(f"{path} is not valid JSON ({e}).") from e


def _check_same_questions(asked: list[dict], answers: list[dict]) -> None:
    if [(q["id"], q["question"]) for q in asked] != [(a["id"], a["question"]) for a in answers]:
        raise DatasetError("questions.json and ground_truth.json do not have the same questions.")
    if not asked or len({q["id"] for q in asked}) != len(asked):
        raise DatasetError("There are no questions, or two have the same id.")


def _check_same_documents(documents: list[dict], corpus: Corpus) -> None:
    """Exactly the same PDFs: a missing one hides answers, an extra one changes the ranking."""
    expected = {(d["file_name"], d["doc_id"]) for d in documents}
    ingested = {(d.file_name, d.doc_id) for d in corpus.documents}
    if expected != ingested:
        names = sorted({name for name, _ in expected ^ ingested})
        raise DatasetError(f"The dataset was not written for the ingested PDFs. Different: {', '.join(names)}.")


def _question(answer: dict, corpus: Corpus) -> Question:
    sources = tuple(_source(answer["id"], source, corpus) for source in answer["sources"])
    if bool(sources) == (answer["support"] == "not_answered"):
        raise DatasetError(f"{answer['id']}: support is {answer['support']!r}, with {len(sources)} sources.")
    notes = [answer["missing_information"]] if "missing_information" in answer else []
    return Question(answer["id"], answer["question"], sources, answer["expected_answer"], (*notes, *answer["flags"]))


def _source(question_id: str, source: dict, corpus: Corpus) -> Source:
    place = source["file_name"], source["page_number"]
    for page in corpus.pages:
        if (page.file_name, page.page_number) == place:
            span = _locate(source["quote"], page.text)
            if span:
                return Source(page.doc_id, page.page_number, *span, text=page.text[slice(*span)])
    raise DatasetError(f"{question_id}: a quote is not exactly once on {place[0]}, page {place[1]}.")


def _locate(quote: str, text: str) -> tuple[int, int] | None:
    """The quote's position, ignoring ALL whitespace, or None if it isn't there exactly once.

    More tolerant than verification.find_evidence, on purpose: these quotes were written by
    people, and a PDF may break a line inside a word ("fan-" / "out").
    """
    positions = [i for i, character in enumerate(text) if not character.isspace()]
    squeezed, wanted = "".join(text.split()), "".join(quote.split())
    first = squeezed.find(wanted)
    if not wanted or first == -1 or squeezed.find(wanted, first + 1) != -1:
        return None
    return positions[first], positions[first + len(wanted) - 1] + 1
