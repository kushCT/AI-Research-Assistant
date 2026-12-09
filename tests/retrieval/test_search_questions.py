"""Regression test: real questions about the sample PDFs must keep finding their answers.

Uses only search(), so another engine can be checked against the same questions. They were
written after reading the PDFs, so they catch regressions; they don't measure real quality
(Feature 7 does). Each answer is an exact piece of page text, which still identifies the
right chunk if the chunk size changes.
"""

from pathlib import Path

import pytest

from research_assistant.retrieval.chunking import chunk_corpus
from research_assistant.storage.corpus import load_corpus
from research_assistant.retrieval.search import BM25Index

GOLDEN = Path(__file__).resolve().parents[1] / "golden"   # real ingest output of pdfs/

ANSWERS = {
    # 01: manual
    "What is the inspection record's system capacity?": "System capacity 12.4 kW",
    "What is the system capacity in kW?": "System capacity 12.4 kW",
    "12.4 kW": "System capacity 12.4 kW",
    "SOL-TEST-014": "Site ID SOL-TEST-014",
    "How many modules were inspected?": "Modules inspected 32",
    "What should I do if a panel is damaged?": "If a panel is damaged",
    "Can I work on the roof in the rain?": "Do not begin work during rain",
    # 02: paper
    "What recall did the hybrid method achieve?": "A hybrid method achieved 0.88",
    "recall-at-five score of semantic retrieval": "achieved 0.83",
    "Which score was 0.83?": "achieved 0.83",
    "How is citation completeness defined?": "We also record citation completeness, defined as the",
    "What are the limitations of the collection?": "The collection is small, synthetic",
    # 03: report
    "When should cached answers be invalidated?": "invalidate derived chunks and cached answers",
    "Why keep both physical page numbers and printed labels?": "Physical page numbers support navigation",
    "What is lexical retrieval good for?": "Lexical retrieval is often effective",
    "How should abstention be measured?": "the rate of appropriate abstention",
    "What does the report say about duplicate detection?": "duplicate detection",
    "How should a prototype record source metadata?": "For a prototype, prefer explicit data structures",
    "evaluation": "Evaluation should include questions",
}

# Known miss, found second: "method" doesn't match "methods" (word forms are deferred).
NOT_FIRST = {"What recall did the hybrid method achieve?"}


@pytest.fixture(scope="module")
def index():
    return BM25Index(chunk_corpus(load_corpus(GOLDEN).pages))


@pytest.mark.parametrize("question, answer", ANSWERS.items())
def test_the_answer_is_in_the_top_three(index, question, answer):
    assert any(answer in hit.chunk.text for hit in index.search(question, top_k=3))


def test_the_answer_is_first_except_for_the_known_miss(index):
    # If this fails because a known miss is now first, that is good news: update NOT_FIRST.
    not_first = {question for question, answer in ANSWERS.items()
                 if answer not in index.search(question, top_k=1)[0].chunk.text}
    assert not_first == NOT_FIRST


@pytest.mark.parametrize("question", [
    "What is the warranty period?", "What is the capital of France?", "battery voltage",
])
def test_these_unanswerable_questions_find_nothing(index, question):
    # They share no term with the PDFs. An unanswerable question that does share one
    # still gets hits; recognising that is Feature 6.
    assert index.search(question) == []
