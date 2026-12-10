"""A small invented dataset: two documents, three questions (one without an answer)."""

import copy
import json

import pytest

from research_assistant.common.models import Document, Page
from research_assistant.storage.corpus import Corpus

PUMP = "Pump manual\nThe pump runs for nine hours.\nClean the filter with a fan-\nout brush."
TANK = "Tank notes\nThe tank holds water.\nThe filter is blue."

TRUTH = {
    "dataset": "pumps", "version": 3,
    "documents": [{"file_name": "pump.pdf", "doc_id": "doc-pump"}, {"file_name": "tank.pdf", "doc_id": "doc-tank"}],
    "answers": [
        {"id": "P-1", "question": "How long does the pump run?", "support": "fully_supported",
         "sources": [{"file_name": "pump.pdf", "page_number": 1, "quote": "pump runs for nine hours"}]},
        {"id": "P-2", "question": "Tell me about the filter brush", "support": "partially_supported",
         "sources": [{"file_name": "pump.pdf", "page_number": 1, "quote": "filter with a fan-out brush."},
                     {"file_name": "tank.pdf", "page_number": 1, "quote": "The filter  is\nblue."}]},
        {"id": "P-3", "question": "What does the pump cost?", "support": "not_answered", "sources": []},
    ],
}


@pytest.fixture
def corpus() -> Corpus:
    return Corpus(
        documents=(Document("doc-pump", "pump.pdf", 1), Document("doc-tank", "tank.pdf", 1)),
        pages=(Page("doc-pump", "pump.pdf", 1, "1", PUMP), Page("doc-tank", "tank.pdf", 1, "1", TANK)))


@pytest.fixture
def truth() -> dict:
    """A copy that a test may change before writing it."""
    return copy.deepcopy(TRUTH)


@pytest.fixture
def write_dataset(tmp_path):
    """write_dataset(truth) -> folder. questions.json gets the same questions unless given."""

    def _write(truth: dict, questions: list[dict] | None = None):
        if questions is None:
            questions = [{"id": a["id"], "question": a["question"]} for a in truth["answers"]]
        (tmp_path / "questions.json").write_text(json.dumps({"questions": questions}))
        (tmp_path / "ground_truth.json").write_text(json.dumps(truth))
        return tmp_path

    return _write
