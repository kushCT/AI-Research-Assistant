"""Split pages into chunks: the units search ranks and the LLM reads (Feature 2).

The one rule: a chunk is an exact slice of one page, text == page.text[start:end].
Positions are computed once from the original text and chunks are only ever cut out of
it; nothing is split and re-joined, so whitespace and line breaks inside a chunk are
exactly as extracted, and Feature 5 can verify quotes against the page text.

How a page is cut:
1. Line units. Each line's words form a unit, spanning its first word's start to its last
   word's end. Lines with no words form no unit. A line longer than max_words is cut into
   pieces of max_words words.
2. Packing. Units are packed greedily into chunks of at most max_words words, overlap
   included. Each chunk may begin with up to overlap_lines units from the end of the
   previous chunk (never its first unit); the oldest are dropped until the next new unit
   fits. A page that fits in max_words is one chunk: the whole page.

What overlap does not do: it keeps a sentence whole only if the sentence starts within
the overlapped lines and fits the budget. Longer facts are still split, and the pieces of
an over-long line never overlap. See the Feature 2 design notes.

Chunks are computed in memory, never stored. To look at them:
    python -m research_assistant.retrieval.chunking data/                                  # summary
    python -m research_assistant.retrieval.chunking data/ --file manual.pdf --page 4       # one page
"""

import argparse
import re
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from research_assistant.storage.corpus import CorpusError, load_corpus
from research_assistant.common.models import Chunk, Page

_WORD = re.compile(r"\S+")

DEFAULT_MAX_WORDS = 250   # ~330 tokens of English; a starting point for Feature 7 to tune
DEFAULT_OVERLAP_LINES = 1


@dataclass(frozen=True)
class _Unit:
    """A run of words that is never split: one line, or one piece of an over-long line."""

    start: int   # offset of its first word in page.text
    end: int     # offset just past its last word
    words: int


def chunk_page(page: Page, max_words: int = DEFAULT_MAX_WORDS,
               overlap_lines: int = DEFAULT_OVERLAP_LINES) -> list[Chunk]:
    """Cut one page into chunks, in order. An empty or whitespace-only page gives []."""
    if max_words < 1:
        raise ValueError(f"max_words must be at least 1, got {max_words}")
    if overlap_lines < 0:
        raise ValueError(f"overlap_lines must be 0 or more, got {overlap_lines}")

    units = list(_line_units(page.text, max_words))
    chunks: list[Chunk] = []
    first_new = 0          # index of the first unit not yet in any chunk
    previous_first = -1    # index of the previous chunk's first unit
    while first_new < len(units):
        # Overlap: up to overlap_lines units before the first new one, but never the previous
        # chunk's first unit. (With today's single size rule that unit could never fit anyway;
        # the bound keeps the guarantee explicit if another stopping rule is ever added.)
        lo = max(first_new - overlap_lines, previous_first + 1)
        words = sum(u.words for u in units[lo:first_new])
        while lo < first_new and words + units[first_new].words > max_words:
            words -= units[lo].words   # drop the oldest overlap unit
            lo += 1
        # New units, while the total (overlap included) stays within max_words. The first new
        # unit always fits (every unit has <= max_words words), so each chunk moves forward.
        hi = first_new
        while hi < len(units) and words + units[hi].words <= max_words:
            words += units[hi].words
            hi += 1
        chunks.append(_make_chunk(page, units[lo].start, units[hi - 1].end))
        previous_first, first_new = lo, hi
    return chunks


def chunk_corpus(pages: Iterable[Page], max_words: int = DEFAULT_MAX_WORDS,
                 overlap_lines: int = DEFAULT_OVERLAP_LINES) -> list[Chunk]:
    """Chunk every page, in page order. Empty pages contribute no chunks."""
    return [chunk for page in pages for chunk in chunk_page(page, max_words, overlap_lines)]


def _line_units(text: str, max_words: int) -> Iterator[_Unit]:
    """One pass over the words. A unit ends at a line break or when it reaches max_words."""
    first_start = last_end = count = 0
    for match in _WORD.finditer(text):
        start, end = match.span()
        if count and (count == max_words or text.find("\n", last_end, start) != -1):
            yield _Unit(first_start, last_end, count)
            count = 0
        if count == 0:
            first_start = start
        last_end, count = end, count + 1
    if count:
        yield _Unit(first_start, last_end, count)


def _make_chunk(page: Page, start: int, end: int) -> Chunk:
    return Chunk(
        chunk_id=f"{page.doc_id}:{page.page_number}:{start}-{end}",
        doc_id=page.doc_id,
        file_name=page.file_name,
        page_number=page.page_number,
        page_label=page.page_label,
        start=start,
        end=end,
        text=page.text[start:end],
    )


# ---- inspect command -------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show how ingested pages are cut into chunks.")
    parser.add_argument("data", type=Path, help="folder with documents.jsonl and pages.jsonl")
    parser.add_argument("--file", help="show the chunks of this document (file name)")
    parser.add_argument("--page", type=int, help="only this physical page (needs --file)")
    parser.add_argument("--max-words", type=int, default=DEFAULT_MAX_WORDS)
    parser.add_argument("--overlap-lines", type=int, default=DEFAULT_OVERLAP_LINES)
    args = parser.parse_args(argv)
    if args.page is not None and args.file is None:
        parser.error("--page needs --file")   # exits with code 2

    try:
        corpus = load_corpus(args.data)
    except CorpusError as e:
        print(e, file=sys.stderr)
        return 1
    settings = f"max_words={args.max_words}, overlap_lines={args.overlap_lines}"

    if args.file is None:
        print(_summary(corpus.documents, corpus.pages, args.max_words, args.overlap_lines, settings))
        return 0

    pages = [p for p in corpus.pages if p.file_name == args.file]
    if not pages:
        print(f"No document named {args.file} in {args.data}.", file=sys.stderr)
        return 1
    if args.page is not None:
        pages = [p for p in pages if p.page_number == args.page]
        if not pages:
            print(f"{args.file} has no page {args.page}.", file=sys.stderr)
            return 1
    for page in pages:
        print(_describe_page(page, chunk_page(page, args.max_words, args.overlap_lines), settings))
    return 0


def _summary(documents, pages, max_words: int, overlap_lines: int, settings: str) -> str:
    chunks = chunk_corpus(pages, max_words, overlap_lines)
    lines = [f"{len(documents)} documents, {len(pages)} pages, {len(chunks)} chunks ({settings})"]
    for doc in documents:
        count = sum(1 for c in chunks if c.doc_id == doc.doc_id)
        lines.append(f"  {doc.file_name}  pages={doc.num_pages}  chunks={count}")
    return "\n".join(lines)


def _describe_page(page: Page, chunks: list[Chunk], settings: str) -> str:
    noun = "chunk" if len(chunks) == 1 else "chunks"
    lines = [f"{page.file_name} page {page.page_number} (label {page.page_label}): "
             f"{len(chunks)} {noun} ({settings})"]
    for number, chunk in enumerate(chunks, start=1):
        words = len(_WORD.findall(chunk.text))
        lines.append(f"[{number}] chars {chunk.start}-{chunk.end}, {words} words, id {chunk.chunk_id}")
        lines += [f"  | {line}" for line in chunk.text.split("\n")]  # "|" makes blank lines visible
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
