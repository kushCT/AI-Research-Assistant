"""Ask every question of a dataset, as the ask command would, and save the replies (Feature 7).

    python -m research_assistant.evaluation.answers <dataset folder> data/           # estimate only: free
    python -m research_assistant.evaluation.answers <dataset folder> data/ --send    # one OpenAI call per question

The model's replies vary, so they are saved with everything that influenced them, and scored
afterwards from the file (report.py). Only the question and the passages found are sent: never the
expected answer.
"""

import argparse
import json
import subprocess
import sys
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from research_assistant.answering.llm import LlmClient, LlmError
from research_assistant.answering.openai_client import (
    MAX_OUTPUT_TOKENS, OpenAIClient, build_request, cost_in_dollars)
from research_assistant.answering.question_answering import INSTRUCTIONS, Answer, Claim, answer_question, build_prompt
from research_assistant.common.models import Chunk
from research_assistant.evaluation.dataset import Dataset, DatasetError, Question, load_dataset
from research_assistant.evaluation.retrieval import Settings
from research_assistant.retrieval.chunking import chunk_corpus
from research_assistant.retrieval.search import DEFAULT_TOP_K, BM25Index
from research_assistant.storage.corpus import Corpus, CorpusError, load_corpus

DEFAULT_MAX_COST = 0.02     # dollars
CHARACTERS_PER_TOKEN = 4    # cautious: the sample PDFs had about 5


@dataclass(frozen=True)
class Reply:
    """What happened for one question. Either answer or error is None."""

    question_id: str
    question: str
    passages: tuple[Chunk, ...]   # what search found and the model was given
    answer: Answer | None
    error: str | None = None


def find_passages(questions: Sequence[Question], corpus: Corpus) -> list[tuple[Question, list[Chunk]]]:
    """The passages that ask would send, with the application's own settings."""
    index = BM25Index(chunk_corpus(corpus.pages))
    return [(question, [hit.chunk for hit in index.search(question.text)]) for question in questions]


def highest_cost(question: Question, passages: Sequence[Chunk]) -> tuple[int, float]:
    """Estimated input tokens, and the cost in dollars if the reply is as long as allowed."""
    if not passages:
        return 0, 0.0   # no call is made
    instructions, prompt, schema = build_prompt(question.text, passages)
    tokens = len(instructions + prompt + json.dumps(schema)) // CHARACTERS_PER_TOKEN
    return tokens, cost_in_dollars(tokens, MAX_OUTPUT_TOKENS)


def ask_all(work: Sequence[tuple[Question, list[Chunk]]], llm: LlmClient, max_cost: float) -> Iterator[Reply]:
    """One reply per question. Stops before a call that could bring the total above max_cost."""
    spent = 0.0
    for question, passages in work:
        highest = highest_cost(question, passages)[1]
        if spent + highest > max_cost:
            return
        try:
            answer = answer_question(question.text, passages, llm)
        except LlmError as e:   # a failed call must not lose the replies already paid for
            spent += highest    # it may have been billed (a reply that was cut off is)
            yield Reply(question.id, question.text, tuple(passages), None, str(e))
            continue
        spent += cost_in_dollars(answer.input_tokens, answer.output_tokens)
        yield Reply(question.id, question.text, tuple(passages), answer)


def describe_conditions(dataset: Dataset, corpus: Corpus) -> dict:
    """Everything besides the questions that influences the replies."""
    request = build_request(INSTRUCTIONS, prompt="", schema={})
    return {
        "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": dataset.name, "dataset_version": dataset.version,
        "doc_ids": sorted(document.doc_id for document in corpus.documents),
        "commit": _git("rev-parse", "HEAD"), "uncommitted_changes": bool(_git("status", "--porcelain")),
        "retrieval": {**asdict(Settings()), "top_k": DEFAULT_TOP_K},
        "request": {key: value for key, value in request.items() if key not in ("input", "text")},
    }


def _git(*arguments: str) -> str | None:
    try:
        result = subprocess.run(["git", *arguments], cwd=Path(__file__).parent, capture_output=True, text=True)
    except OSError:   # git is not installed
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def save_run(path: Path, conditions: dict, replies: Sequence[Reply]) -> None:
    run = {"conditions": conditions, "replies": [asdict(reply) for reply in replies]}
    path.write_text(json.dumps(run, indent=1, ensure_ascii=False), encoding="utf-8")


def load_run(path: Path) -> tuple[dict, list[Reply]]:
    """Raises DatasetError if the file is missing or is not a saved run."""
    try:
        run = json.loads(path.read_text(encoding="utf-8"))
        return run["conditions"], [_reply(data) for data in run["replies"]]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise DatasetError(f"{path} can't be read as a saved run ({e!r}).") from e


def _reply(data: dict) -> Reply:
    answer = data["answer"]
    if answer is not None:
        claims = tuple(Claim(c["text"], c["quote"], Chunk(**c["chunk"])) for c in answer["claims"])
        answer = Answer(claims, answer["input_tokens"], answer["output_tokens"])
    return Reply(data["question_id"], data["question"], tuple(Chunk(**c) for c in data["passages"]),
                 answer, data["error"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask every question of a dataset and save the replies.")
    parser.add_argument("dataset", type=Path, help="folder with questions.json and ground_truth.json")
    parser.add_argument("data", type=Path, help="folder with the ingested PDFs")
    parser.add_argument("--send", action="store_true", help="call OpenAI; without it, only the cost is estimated")
    parser.add_argument("--max-cost", type=float, default=DEFAULT_MAX_COST, help="stop before spending more dollars")
    args = parser.parse_args(argv)

    try:
        corpus = load_corpus(args.data)
        dataset = load_dataset(args.dataset, corpus)
        work = find_passages(dataset.questions, corpus)
        estimates = [highest_cost(question, passages) for question, passages in work]
        print(f"{sum(bool(passages) for _, passages in work)} calls, about {sum(t for t, _ in estimates)} input tokens. "
              f"At most about ${sum(c for _, c in estimates):.4f}, if every reply has the maximum length.")
        if not args.send:
            print("Nothing was sent. Add --send to call OpenAI.")
            return 0
        llm = OpenAIClient()
    except (CorpusError, DatasetError, LlmError) as e:
        print(e, file=sys.stderr)
        return 1

    conditions = describe_conditions(dataset, corpus)
    folder = args.dataset / "runs"   # with the dataset, not in this repository
    folder.mkdir(exist_ok=True)
    path = folder / f"{conditions['started'].replace(':', '').removesuffix('+0000')}.json"
    replies: list[Reply] = []
    for reply in ask_all(work, llm, args.max_cost):
        replies.append(reply)
        save_run(path, conditions, replies)   # after every reply: each one was paid for
        print(f"{reply.question_id}: {reply.error or f'{len(reply.answer.claims)} claims'}")
    answers = [reply.answer for reply in replies if reply.answer]
    tokens = sum(a.input_tokens for a in answers), sum(a.output_tokens for a in answers)
    print(f"{tokens[0]} input + {tokens[1]} output tokens, about ${cost_in_dollars(*tokens):.4f}")
    if len(replies) < len(work):
        print(f"Stopped at --max-cost: {len(work) - len(replies)} questions were not asked.")
    if replies:
        print(f"Saved: {path}")
    return 0 if len(answers) == len(work) else 1


if __name__ == "__main__":
    sys.exit(main())
