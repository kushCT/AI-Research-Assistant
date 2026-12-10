"""Find the chunks most likely to answer a question: BM25 keyword search (Feature 3).

The rest of the system should use only search(question, top_k) -> list[SearchHit], so that
another engine (e.g. Elasticsearch) can replace BM25Index. For any engine: the question is
raw text, and [] means "nothing matched", never "the search failed" (a failure must raise).

How a chunk is scored: for each question term it contains, add
    idf(term) * count * (k1 + 1) / (count + k1 * (1 - b + b * length / average_length))
- idf:   terms found in few chunks are worth more.
- count: occurrences in the chunk. Repeats add less and less; k1 sets how quickly.
- b:     how strongly chunks longer than average are penalised (0 = not at all).

To try it:
    python -m research_assistant.retrieval.search data/ "How many modules were inspected?"
"""

import argparse
import math
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from research_assistant.retrieval.chunking import chunk_corpus
from research_assistant.storage.corpus import CorpusError, load_corpus
from research_assistant.common.models import Chunk
from research_assistant.retrieval.tokenization import tokenize

DEFAULT_TOP_K = 8   # 5 left out sources more often on real questions (Feature 8)
DEFAULT_K1 = 1.5   # common defaults; Feature 7 can tune them
DEFAULT_B = 0.75


@dataclass(frozen=True)
class SearchHit:
    """A chunk that matched. Scores only rank the hits of one question: they are not a
    confidence, and can't be compared between questions."""

    chunk: Chunk
    score: float


class BM25Index:
    """An in-memory inverted index: for each term, the chunks that contain it.

    Never changes after it is built. New chunks need a new index, because every chunk
    influences idf and the average length, and so every score.
    """

    def __init__(self, chunks: Iterable[Chunk], k1: float = DEFAULT_K1, b: float = DEFAULT_B) -> None:
        if k1 < 0:
            raise ValueError(f"k1 must be 0 or more, got {k1}")
        if not 0 <= b <= 1:
            raise ValueError(f"b must be between 0 and 1, got {b}")
        self._k1 = k1
        self._b = b
        self._chunks = tuple(chunks)
        self._positions = {chunk.chunk_id: i for i, chunk in enumerate(self._chunks)}
        self._lengths: list[int] = []   # number of terms in each chunk, by position
        self._postings: dict[str, dict[int, int]] = {}   # term -> {position: count}
        for position, chunk in enumerate(self._chunks):
            terms = tokenize(chunk.text)
            self._lengths.append(len(terms))
            for term, count in Counter(terms).items():
                self._postings.setdefault(term, {})[position] = count
        # max() only avoids 0/0 for an empty index, which has no terms to score anyway.
        self._average_length = sum(self._lengths) / max(len(self._chunks), 1)

    def search(self, question: str, top_k: int = DEFAULT_TOP_K) -> list[SearchHit]:
        """The best top_k chunks, best first; equal scores keep corpus order.

        Only chunks sharing a term with the question are ever scored, so a question with no
        search terms ("How is it?") or no matching ones gives [].
        """
        if top_k < 1:
            raise ValueError(f"top_k must be at least 1, got {top_k}")
        scores: defaultdict[int, float] = defaultdict(float)   # position -> score so far
        for term in self._known_terms(question):
            for position in self._postings[term]:
                scores[position] += self._term_score(term, position)
        best = sorted(scores, key=lambda position: (-scores[position], position))[:top_k]
        return [SearchHit(self._chunks[position], scores[position]) for position in best]

    def explain(self, question: str, chunk: Chunk) -> dict[str, float]:
        """The points each question term gives this chunk; they add up to its score.

        Specific to BM25, for debugging: not part of what another engine must offer.
        """
        position = self._positions.get(chunk.chunk_id)
        if position is None:
            raise ValueError(f"chunk {chunk.chunk_id} is not in this index")
        return {term: self._term_score(term, position)
                for term in self._known_terms(question) if position in self._postings[term]}

    def _known_terms(self, question: str) -> list[str]:
        """The question's distinct terms that occur in some chunk. Sorted, because adding
        floats in another order can change the last digit, and with it a tie."""
        return sorted(term for term in set(tokenize(question)) if term in self._postings)

    def _idf(self, term: str) -> float:
        containing = len(self._postings[term])
        # "1 +" keeps this above 0 even for a term that is in every chunk.
        return math.log(1 + (len(self._chunks) - containing + 0.5) / (containing + 0.5))

    def _term_score(self, term: str, position: int) -> float:
        count = self._postings[term][position]
        relative_length = self._lengths[position] / self._average_length
        damping = self._k1 * (1 - self._b + self._b * relative_length)
        return self._idf(term) * count * (self._k1 + 1) / (count + damping)


# ---- search command --------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Find the chunks that best match a question.")
    parser.add_argument("data", type=Path, help="folder with documents.jsonl and pages.jsonl")
    parser.add_argument("question", help="the question, in quotes")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K, help="most chunks to show")
    args = parser.parse_args(argv)
    if args.top_k < 1:
        parser.error("--top-k must be at least 1")   # exits with code 2

    try:
        corpus = load_corpus(args.data)
    except CorpusError as e:
        print(e, file=sys.stderr)
        return 1

    terms = list(dict.fromkeys(tokenize(args.question)))   # distinct, in question order
    if not terms:
        print("The question has no searchable words.")
        return 0
    print(f"Search terms: {', '.join(terms)}")
    index = BM25Index(chunk_corpus(corpus.pages))
    hits = index.search(args.question, args.top_k)
    if not hits:
        print("No matching chunks.")
    for rank, hit in enumerate(hits, start=1):
        print(_describe_hit(rank, hit, index.explain(args.question, hit.chunk)))
    return 0


def _describe_hit(rank: int, hit: SearchHit, points: dict[str, float]) -> str:
    """Source, score, points per term (most first), and the lines containing a search term."""
    chunk = hit.chunk
    by_points = sorted(points.items(), key=lambda item: -item[1])
    lines = [f"\n[{rank}] {chunk.file_name} page {chunk.page_number} (label {chunk.page_label}), "
             f"score {hit.score:.2f}",
             "  " + " + ".join(f"{term} {score:.2f}" for term, score in by_points)]
    lines += [f"  | {line}" for line in chunk.text.split("\n") if not points.keys().isdisjoint(tokenize(line))]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
