"""Regression test: real questions about the sample PDFs must keep finding their answers.

Uses only search(), so another engine can be checked against the same questions. They were
written after reading the PDFs, so they catch regressions; they don't measure real quality
(Feature 7 does). Each answer is an exact piece of page text, which still identifies the
right chunk if the chunk size changes.
"""

from pathlib import Path

import pytest
from sample_questions import ANSWERS, MISSED_BY_SEARCH, REWORDED

from research_assistant.retrieval.chunking import chunk_corpus
from research_assistant.storage.corpus import load_corpus
from research_assistant.retrieval.search import BM25Index

GOLDEN = Path(__file__).resolve().parents[1] / "golden"   # real ingest output of pdfs/

# Known miss, found second: "method" doesn't match "methods" (word forms are deferred).
NOT_FIRST = {"What recall did the hybrid method achieve?"}


@pytest.fixture(scope="module")
def index():
    return BM25Index(chunk_corpus(load_corpus(GOLDEN).pages))


@pytest.mark.parametrize("question, answer", (ANSWERS | REWORDED).items())
def test_the_answer_is_in_the_top_three(index, question, answer):
    assert any(answer in hit.chunk.text for hit in index.search(question, top_k=3))


def test_the_answer_is_first_except_for_the_known_miss(index):
    # If this fails because a known miss is now first, that is good news: update NOT_FIRST.
    not_first = {question for question, answer in ANSWERS.items()
                 if answer not in index.search(question, top_k=1)[0].chunk.text}
    assert not_first == NOT_FIRST


@pytest.mark.parametrize("question, answer", MISSED_BY_SEARCH.items())
def test_known_misses_are_still_missed(index, question, answer):
    # If this fails, that is good news: move the question to REWORDED.
    assert any(answer in page.text for page in load_corpus(GOLDEN).pages)
    assert not any(answer in hit.chunk.text for hit in index.search(question))


@pytest.mark.parametrize("question", [
    "What is the warranty period?", "What is the capital of France?", "battery voltage",
])
def test_these_unanswerable_questions_find_nothing(index, question):
    # They share no term with the PDFs. An unanswerable question that does share one
    # still gets hits; recognising that is left to the model (test_live_answers.py).
    assert index.search(question) == []
