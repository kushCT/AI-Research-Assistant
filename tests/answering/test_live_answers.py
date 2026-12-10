"""The sample questions, answered by the real model. Costs about $0.004, so never run by default:

    .venv/bin/python -m pytest -m live -s        # -s shows the answers and the cost

Run it after changing the prompt, the model or the settings. It checks that each answer cites
the right passage and that every quote passes verification. Whether the wording is right still
needs a reader (Feature 7). The model can answer differently each time, so look at a failure
before assuming the code is broken.
"""

from pathlib import Path

import pytest
from sample_questions import ANSWERS, MISSED_BY_SEARCH, REWORDED, UNANSWERABLE

from research_assistant.answering.openai_client import OpenAIClient, cost_in_dollars
from research_assistant.answering.question_answering import answer_question
from research_assistant.answering.verification import verify_answer
from research_assistant.retrieval.chunking import chunk_corpus
from research_assistant.retrieval.search import BM25Index
from research_assistant.storage.corpus import load_corpus

pytestmark = pytest.mark.live

GOLDEN = Path(__file__).resolve().parents[1] / "golden"   # real ingest output of pdfs/


@pytest.fixture(scope="module")
def ask():
    """ask(question) -> Answer. Prints every answer, and the total cost at the end."""
    index, llm = BM25Index(chunk_corpus(load_corpus(GOLDEN).pages)), OpenAIClient()
    answers = []

    def _ask(question: str):
        answer = answer_question(question, [hit.chunk for hit in index.search(question)], llm)
        answers.append(answer)
        print(f"\n{question}", *(f"\n  - {c.text}  <- {c.quote!r}" for c in answer.claims))
        return answer

    yield _ask
    tokens = sum(a.input_tokens for a in answers), sum(a.output_tokens for a in answers)
    print(f"\n{len(answers)} answers: {tokens[0]} input + {tokens[1]} output tokens, "
          f"about ${cost_in_dollars(*tokens):.4f}")


@pytest.mark.parametrize("question, expected", (ANSWERS | REWORDED).items())
def test_cites_the_right_passage_with_real_quotes(ask, question, expected):
    answer = verify_answer(ask(question))
    assert answer.rejected == ()
    assert any(expected in claim.chunk.text for claim in answer.claims)


@pytest.mark.parametrize("question", [*UNANSWERABLE, *MISSED_BY_SEARCH])
def test_makes_no_claim_when_the_passages_do_not_answer(ask, question):
    # Not even "the document does not say": it may say so in a passage that search missed.
    assert ask(question).claims == ()
