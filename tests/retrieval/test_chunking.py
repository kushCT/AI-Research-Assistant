"""chunk_page: line-based chunks that are always exact slices of one page."""

import random
import re
from pathlib import Path

import pytest

from research_assistant.retrieval.chunking import chunk_corpus, chunk_page, main
from research_assistant.storage.corpus import load_corpus
from research_assistant.common.models import Page

GOLDEN = Path(__file__).resolve().parents[1] / "golden"   # real ingest output of pdfs/

# The worked example from the Feature 2 design: a sentence runs across a line break.
EXAMPLE = (
    "Panels should be cleaned twice a year.\n"   # L1 [0,38)   7 words
    "Use soft water; never use\n"                # L2 [39,64)  5 words
    "pressure washers on the glass.\n"           # L3 [65,95)  5 words
    "Inspect the inverter monthly."              # L4 [96,125) 4 words
)


def _page(text: str, number: int = 3) -> Page:
    return Page(doc_id="d" * 64, file_name="guide.pdf", page_number=number, page_label="iv", text=text)


def _spans(chunks) -> list[tuple[int, int]]:
    return [(c.start, c.end) for c in chunks]


def _words(text: str) -> int:
    return len(re.findall(r"\S+", text))


# ---- the worked example ----------------------------------------------------------

def test_worked_example_from_the_design():
    chunks = chunk_page(_page(EXAMPLE), max_words=12, overlap_lines=1)

    assert _spans(chunks) == [(0, 64), (39, 95), (65, 125)]
    assert chunks[0].text == "Panels should be cleaned twice a year.\nUse soft water; never use"
    # The sentence split across L2/L3 is cut in chunk 1 and whole in chunk 2, thanks to overlap.
    assert "Use soft water; never use\npressure washers on the glass." == chunks[1].text
    assert [_words(c.text) for c in chunks] == [12, 10, 9]


def test_chunk_carries_its_page_and_a_positional_id():
    chunk = chunk_page(_page(EXAMPLE), max_words=12)[1]

    assert (chunk.doc_id, chunk.file_name, chunk.page_number, chunk.page_label) == ("d" * 64, "guide.pdf", 3, "iv")
    assert chunk.chunk_id == f"{'d' * 64}:3:39-95"


# ---- whole pages, empty pages ------------------------------------------------------

def test_page_within_max_words_is_one_chunk_equal_to_the_page():
    chunks = chunk_page(_page(EXAMPLE), max_words=250)
    assert len(chunks) == 1
    assert (chunks[0].start, chunks[0].end, chunks[0].text) == (0, len(EXAMPLE), EXAMPLE)


@pytest.mark.parametrize("text", ["", "   ", "\n\n", " \t\n   "])
def test_empty_or_whitespace_only_page_has_no_chunks(text):
    assert chunk_page(_page(text)) == []


def test_whitespace_inside_a_chunk_is_kept_exactly():
    # Nothing is split and re-joined: the blank line and the double space survive.
    text = "First  line\n\nSecond line"
    assert chunk_page(_page(text))[0].text == text


def test_leading_and_trailing_whitespace_is_outside_the_chunk():
    text = "\n  First line\nSecond line  \n"
    chunk = chunk_page(_page(text))[0]
    assert chunk.text == "First line\nSecond line"
    assert chunk.text == text[chunk.start:chunk.end]


# ---- size limit and overlap ---------------------------------------------------------

def test_overlap_counts_toward_max_words_and_is_dropped_when_it_does_not_fit():
    # Lines of 5, 5 and 8 words, max 12. Chunk 2 would be L2 (overlap, 5) + L3 (8) = 13 > 12,
    # so the overlap is dropped rather than exceeding the limit.
    text = "a a a a a\nb b b b b\nc c c c c c c c"
    chunks = chunk_page(_page(text), max_words=12, overlap_lines=1)

    assert [c.text for c in chunks] == ["a a a a a\nb b b b b", "c c c c c c c c"]


def test_overlap_lines_zero_gives_adjacent_chunks_without_repeats():
    chunks = chunk_page(_page(EXAMPLE), max_words=12, overlap_lines=0)
    assert _spans(chunks) == [(0, 64), (65, 125)]


def test_overlap_of_two_lines_shrinks_to_fit():
    # Design exercise: overlap_lines=2 would start chunk 2 at L1 (the previous chunk's first
    # unit, never allowed) so the candidate overlap is just L2; L2 + L3 = 10 fits.
    chunks = chunk_page(_page(EXAMPLE), max_words=12, overlap_lines=2)
    assert _spans(chunks)[1] == (39, 95)


# ---- lines longer than max_words ------------------------------------------------------

def test_line_longer_than_max_words_is_cut_into_word_pieces_without_overlap():
    words = [f"w{i}" for i in range(600)]
    text = " ".join(words)  # one line, 600 words
    chunks = chunk_page(_page(text), max_words=250, overlap_lines=1)

    assert [_words(c.text) for c in chunks] == [250, 250, 100]
    assert chunks[0].text.split()[-1] == "w249" and chunks[1].text.split()[0] == "w250"
    assert all(c.text == text[c.start:c.end] for c in chunks)


def test_long_line_between_short_lines():
    text = "short one\n" + " ".join(["x"] * 7) + "\nshort two"
    chunks = chunk_page(_page(text), max_words=4, overlap_lines=1)

    # Units: "short one"(2), "x x x x"(4), "x x x"(3), "short two"(2). No two neighbours fit in
    # 4 words, so each chunk is one unit, and an overlap could only be the previous chunk's
    # first unit, which is never reused.
    assert [c.text for c in chunks] == ["short one", "x x x x", "x x x", "short two"]


# ---- parameters -----------------------------------------------------------------------

@pytest.mark.parametrize("max_words, overlap_lines", [(0, 1), (-5, 1), (10, -1)])
def test_invalid_parameters_raise(max_words, overlap_lines):
    with pytest.raises(ValueError):
        chunk_page(_page(EXAMPLE), max_words=max_words, overlap_lines=overlap_lines)


# ---- the guarantees, on many generated pages --------------------------------------------

def _random_page_text(rng: random.Random) -> str:
    lines = []
    for _ in range(rng.randint(0, 40)):
        kind = rng.random()
        if kind < 0.1:
            lines.append("")                                         # blank line
        elif kind < 0.15:
            lines.append(" ".join(["long"] * rng.randint(20, 120)))  # very long line
        else:
            lines.append(" ".join(rng.choice(["solar", "2.5", "kW", "—", "Q2", "e.g."])
                                  for _ in range(rng.randint(1, 15))))
    return "\n".join(lines)


def test_guarantees_hold_on_generated_pages():
    rng = random.Random(20261209)  # fixed seed: the same 300 pages every run
    for _ in range(300):
        text = _random_page_text(rng)
        max_words, overlap = rng.randint(1, 60), rng.randint(0, 3)
        page = _page(text)
        chunks = chunk_page(page, max_words=max_words, overlap_lines=overlap)

        for c in chunks:
            assert c.text == page.text[c.start:c.end]               # exact slice
            assert 1 <= _words(c.text) <= max_words                 # limit includes overlap
            assert c.text == c.text.strip()                         # no edge whitespace
        assert all(a.start < b.start and a.end < b.end for a, b in zip(chunks, chunks[1:]))
        assert len({c.chunk_id for c in chunks}) == len(chunks)     # unique ids
        covered = [any(c.start <= m.start() and m.end() <= c.end for c in chunks)
                   for m in re.finditer(r"\S+", text)]
        assert all(covered)                                         # no word lost
        assert chunk_page(page, max_words=max_words, overlap_lines=overlap) == chunks  # deterministic


# ---- chunk_corpus -----------------------------------------------------------------------

def test_chunk_corpus_is_every_page_chunked_in_order():
    pages = load_corpus(GOLDEN).pages
    chunks = chunk_corpus(pages, max_words=250, overlap_lines=1)

    expected = [c for page in pages for c in chunk_page(page, max_words=250, overlap_lines=1)]
    assert chunks == expected
    assert len({c.chunk_id for c in chunks}) == len(chunks)          # unique across documents
    assert not any(c.file_name == "04_scanned_image_only.pdf" for c in chunks)  # empty page: none


# ---- the inspect command -------------------------------------------------------------------

def test_cli_summary_lists_every_document(capsys):
    assert main([str(GOLDEN)]) == 0
    out = capsys.readouterr().out
    chunks = chunk_corpus(load_corpus(GOLDEN).pages)

    assert f"4 documents, 12 pages, {len(chunks)} chunks (max_words=250, overlap_lines=1)" in out
    assert "04_scanned_image_only.pdf  pages=1  chunks=0" in out


def test_cli_shows_one_page_with_offsets_and_text(capsys):
    assert main([str(GOLDEN), "--file", "03_report_front_matter.pdf", "--page", "4"]) == 0
    out = capsys.readouterr().out
    page = next(p for p in load_corpus(GOLDEN).pages
                if p.file_name == "03_report_front_matter.pdf" and p.page_number == 4)
    chunk = chunk_page(page)[0]

    assert "03_report_front_matter.pdf page 4 (label 1): 1 chunk" in out
    assert f"chars {chunk.start}-{chunk.end}" in out and chunk.chunk_id in out
    assert all(f"  | {line}" in out for line in chunk.text.split("\n"))  # every line shown


def test_cli_small_max_words_shows_overlap(capsys):
    assert main([str(GOLDEN), "--file", "01_text_manual.pdf", "--page", "1",
                 "--max-words", "40", "--overlap-lines", "1"]) == 0
    out = capsys.readouterr().out
    assert "max_words=40, overlap_lines=1" in out and "[2]" in out


@pytest.mark.parametrize("args, message", [
    (["--file", "missing.pdf"], "No document named missing.pdf"),
    (["--file", "01_text_manual.pdf", "--page", "9"], "01_text_manual.pdf has no page 9"),
])
def test_cli_unknown_file_or_page_exits_1(capsys, args, message):
    assert main([str(GOLDEN), *args]) == 1
    assert message in capsys.readouterr().err


def test_cli_unreadable_corpus_exits_1(tmp_path, capsys):
    assert main([str(tmp_path)]) == 1
    assert "Run ingest first" in capsys.readouterr().err


def test_cli_page_without_file_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as info:
        main([str(GOLDEN), "--page", "1"])
    assert info.value.code == 2
