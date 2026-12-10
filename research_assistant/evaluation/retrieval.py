"""Measure how well search finds the passages that answer a question (Feature 7).

Free and local: no model is called, and the same input always gives the same numbers.

    python -m research_assistant.evaluation.retrieval <dataset folder> data/                  # today's settings
    python -m research_assistant.evaluation.retrieval <dataset folder> data/ --max-words 150 400

With several values, every combination is compared with today's settings.

A source counts as found at the rank of the first chunk that contains all of it.
- Recall@K: the share of a question's sources found in the top K chunks.
- Recall within N words: the same, for as many top chunks as fit in N words. Use this to compare
  chunk sizes: five large chunks find more than five small ones partly by being larger.
- MRR: 1 / rank of the first source found (0 if none). It ignores all the others.
Each is averaged over the questions that have sources.
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import accumulate, product
from pathlib import Path

from research_assistant.common.models import Chunk, Page
from research_assistant.evaluation.dataset import DatasetError, Question, Source, load_dataset
from research_assistant.retrieval.chunking import DEFAULT_MAX_WORDS, DEFAULT_OVERLAP_LINES, chunk_corpus
from research_assistant.retrieval.search import DEFAULT_B, DEFAULT_K1, DEFAULT_TOP_K, BM25Index
from research_assistant.storage.corpus import CorpusError, load_corpus

DEFAULT_WORDS = 1750   # about what the model is sent: eight chunks of today's size


@dataclass(frozen=True)
class Settings:
    """The defaults are what the application uses."""

    max_words: int = DEFAULT_MAX_WORDS
    overlap_lines: int = DEFAULT_OVERLAP_LINES
    k1: float = DEFAULT_K1
    b: float = DEFAULT_B


@dataclass(frozen=True)
class Ranking:
    """Where search put one question's sources. None: not found, however far down you look."""

    question_id: str
    ranks: tuple[int | None, ...]   # per source; 1 is the best
    words: tuple[int | None, ...]   # per source: words in all chunks down to that rank

    def recall_at(self, k: int) -> float:
        return sum(rank is not None and rank <= k for rank in self.ranks) / len(self.ranks)

    def recall_within(self, words: int) -> float:
        return sum(needed is not None and needed <= words for needed in self.words) / len(self.words)

    def reciprocal_rank(self) -> float:
        return max((1 / rank for rank in self.ranks if rank is not None), default=0.0)


def rank_sources(questions: Sequence[Question], pages: Sequence[Page], settings: Settings) -> list[Ranking]:
    """One Ranking per question that has sources; the others have nothing to find."""
    chunks = chunk_corpus(pages, settings.max_words, settings.overlap_lines)
    index = BM25Index(chunks, settings.k1, settings.b)
    rankings = []
    for question in questions:
        if question.sources:
            found = [hit.chunk for hit in index.search(question.text, top_k=max(len(chunks), 1))]
            words = list(accumulate(len(chunk.text.split()) for chunk in found))
            ranks = tuple(source_rank(source, found) for source in question.sources)
            rankings.append(Ranking(question.id, ranks, tuple(rank and words[rank - 1] for rank in ranks)))
    return rankings


def source_rank(source: Source, chunks: Sequence[Chunk]) -> int | None:
    """The position (from 1) of the first chunk that contains the whole source."""
    for rank, chunk in enumerate(chunks, start=1):
        if ((chunk.doc_id, chunk.page_number) == (source.doc_id, source.page_number)
                and chunk.start <= source.start and source.end <= chunk.end):
            return rank
    return None


def mean(rankings: Sequence[Ranking], metric: Callable[[Ranking], float]) -> float:
    return sum(map(metric, rankings)) / len(rankings)


def main(argv: list[str] | None = None) -> int:
    today = Settings()
    parser = argparse.ArgumentParser(description="Measure how well search finds the answers of a dataset.")
    parser.add_argument("dataset", type=Path, help="folder with questions.json and ground_truth.json")
    parser.add_argument("data", type=Path, help="folder with the ingested PDFs")
    parser.add_argument("--max-words", type=int, nargs="+", default=[today.max_words])
    parser.add_argument("--overlap-lines", type=int, nargs="+", default=[today.overlap_lines])
    parser.add_argument("--k1", type=float, nargs="+", default=[today.k1])
    parser.add_argument("--b", type=float, nargs="+", default=[today.b])
    parser.add_argument("--words", type=int, default=DEFAULT_WORDS, help="N for recall within N words")
    args = parser.parse_args(argv)
    if args.words < 1:
        parser.error("--words must be at least 1")

    combinations = [Settings(*values) for values in product(args.max_words, args.overlap_lines, args.k1, args.b)]
    try:
        corpus = load_corpus(args.data)
        dataset = load_dataset(args.dataset, corpus)
        if not any(question.sources for question in dataset.questions):
            raise DatasetError("No question has a source, so there is nothing to find.")
        baseline = rank_sources(dataset.questions, corpus.pages, today)
        results = [(settings, rank_sources(dataset.questions, corpus.pages, settings))
                   for settings in combinations if settings != today]
    except (CorpusError, DatasetError) as e:
        print(e, file=sys.stderr)
        return 1
    except ValueError as e:   # a setting out of range, such as --max-words 0
        parser.error(str(e))

    print(f"{dataset.name}, version {dataset.version}: {len(baseline)} questions with sources, "
          f"{len(dataset.questions) - len(baseline)} without (not measured here)\n")
    if not results:
        print(_describe_questions(baseline), end="\n\n")
    print(_describe_settings([(today, baseline), *results], args.words))
    return 0


def _describe_questions(rankings: Sequence[Ranking]) -> str:
    lines = ["Rank of each source, in the dataset's order (- = not found):"]
    for ranking in rankings:
        ranks = " ".join("-" if rank is None else str(rank) for rank in ranking.ranks)
        lines.append(f"  {ranking.question_id}: {ranks}")
    return "\n".join(lines)


def _describe_settings(results: Sequence[tuple[Settings, list[Ranking]]], words: int) -> str:
    """One row per setting; the first one is the baseline the others are compared with."""
    within = f"R {words}w"
    lines = [f"{'words':>6}{'overlap':>8}{'k1':>6}{'b':>6} |{'R@1':>6}{'R@3':>6}{'R@5':>6}{'R@8':>6}{'R@10':>6}"
             f"{f'all@{DEFAULT_TOP_K}':>8}{'MRR':>6}{within:>9}"]
    baseline = results[0][1]
    for settings, rankings in results:
        recalls = "".join(f"{mean(rankings, lambda r: r.recall_at(k)):6.2f}" for k in (1, 3, 5, 8, 10))
        complete = f"{sum(r.recall_at(DEFAULT_TOP_K) == 1 for r in rankings)}/{len(rankings)}"
        lines.append(f"{settings.max_words:6}{settings.overlap_lines:8}{settings.k1:6g}{settings.b:6g} |{recalls}"
                     f"{complete:>8}{mean(rankings, Ranking.reciprocal_rank):6.2f}"
                     f"{mean(rankings, lambda r: r.recall_within(words)):9.2f}")
        if rankings is not baseline:
            changes = [(new.question_id, new.recall_within(words) - old.recall_within(words))
                       for new, old in zip(rankings, baseline, strict=True)]
            better = " ".join(name for name, change in changes if change > 0) or "none"
            worse = " ".join(name for name, change in changes if change < 0) or "none"
            lines.append(f"       within {words} words: better {better}; worse {worse}")
    lines += ["", f"First row: today's settings. all@{DEFAULT_TOP_K}: questions with every source in the top {DEFAULT_TOP_K}, "
                  "which is what the model is sent.",
              f"One question is worth {1 / len(baseline):.2f}, so small differences mean little."]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
