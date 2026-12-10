"""BM25Index: which chunks are found, in what order, and with exactly which scores."""

import math
from pathlib import Path

import pytest

from research_assistant.common.models import Chunk
from research_assistant.retrieval.search import BM25Index, main

GOLDEN = Path(__file__).resolve().parents[1] / "golden"   # real ingest output of pdfs/


def make_chunks(*texts: str) -> list[Chunk]:
    """One chunk per text, on pages 1, 2, 3, ... of the same document."""
    return [Chunk(chunk_id=f"doc:{n}:0-{len(text)}", doc_id="doc", file_name="a.pdf",
                  page_number=n, page_label=str(n), start=0, end=len(text), text=text)
            for n, text in enumerate(texts, start=1)]


def found_pages(hits) -> list[int]:
    return [hit.chunk.page_number for hit in hits]


# ---- scores worked out by hand -----------------------------------------------------------
#
# Three chunks of 4, 2 and 3 terms, so the average length is 3. With k1=1.5 and b=0.75:
#   idf(panel), in 2 of 3 chunks: ln(1 + 1.5/2.5) = ln(1.6)
#   idf(cable), in 1 of 3 chunks: ln(1 + 2.5/1.5) = ln(8/3)
#   k1 * (1 - b + b * length/average): 1.875 for 4 terms, 1.125 for 2 terms

HAND_CHUNKS = make_chunks("panel panel cable inverter", "panel roof", "roof rain glass")
PANEL_PAGE_1 = math.log(1.6) * (2 * 2.5) / (2 + 1.875)     # 0.606
PANEL_PAGE_2 = math.log(1.6) * (1 * 2.5) / (1 + 1.125)     # 0.553
CABLE_PAGE_1 = math.log(8 / 3) * (1 * 2.5) / (1 + 1.875)   # 0.853


def test_scores_match_the_hand_calculation():
    hits = BM25Index(HAND_CHUNKS).search("panel cable")

    assert [hit.chunk for hit in hits] == HAND_CHUNKS[:2]   # page 3 has neither term
    assert hits[0].score == pytest.approx(PANEL_PAGE_1 + CABLE_PAGE_1)
    assert hits[1].score == pytest.approx(PANEL_PAGE_2)


def test_explain_gives_the_points_per_term():
    index = BM25Index(HAND_CHUNKS)

    points = index.explain("Which panel has a cable and a battery?", HAND_CHUNKS[0])

    assert points == pytest.approx({"panel": PANEL_PAGE_1, "cable": CABLE_PAGE_1})
    assert index.explain("panel cable", HAND_CHUNKS[2]) == {}


def test_explain_adds_up_to_the_search_score():
    index = BM25Index(HAND_CHUNKS)
    question = "roof panel inverter rain"
    for hit in index.search(question):
        assert sum(index.explain(question, hit.chunk).values()) == pytest.approx(hit.score)


def test_explain_rejects_a_chunk_that_is_not_in_the_index():
    other = make_chunks("a different text")[0]
    with pytest.raises(ValueError, match="not in this index"):
        BM25Index(HAND_CHUNKS).explain("panel", other)


# ---- the three ideas behind BM25 ---------------------------------------------------------

def test_a_rare_term_counts_more_than_a_common_one():
    index = BM25Index(make_chunks("panel cable", "panel roof", "panel rain", "glass inverter"))
    assert found_pages(index.search("panel inverter"))[0] == 4


def test_repeating_a_term_helps_less_each_time():
    # Same length everywhere, so only the number of occurrences differs: 1, 2, 3.
    chunks = make_chunks("panel x1 x2", "panel panel x3", "panel panel panel", "x4 x5 x6")
    three, two, one = BM25Index(chunks).search("panel")

    assert found_pages([three, two, one]) == [3, 2, 1]
    assert two.score - one.score > three.score - two.score > 0


def test_a_shorter_chunk_wins_when_the_matches_are_equal():
    index = BM25Index(make_chunks("panel cable roof rain glass inverter", "panel cable"))
    assert found_pages(index.search("panel")) == [2, 1]


def test_a_term_in_every_chunk_still_scores_above_zero():
    # The formula without "1 +" gives a negative idf here, so matching would lower the score.
    hits = BM25Index(make_chunks("panel", "panel", "panel")).search("panel")
    assert len(hits) == 3
    assert all(hit.score > 0 for hit in hits)


# ---- which chunks are returned -----------------------------------------------------------

def test_at_most_top_k_hits_and_eight_by_default():
    index = BM25Index(make_chunks(*["panel"] * 10))
    assert len(index.search("panel")) == 8
    assert len(index.search("panel", top_k=2)) == 2
    assert len(index.search("panel", top_k=100)) == 10


def test_equal_scores_keep_corpus_order():
    index = BM25Index(make_chunks("roof", "panel", "panel", "panel"))
    assert found_pages(index.search("panel", top_k=2)) == [2, 3]


def test_neighbouring_chunks_that_overlap_are_both_returned():
    # Decision F3-6: skipping a neighbour to save one repeated line could drop the answer.
    page = "cleaning rules\nuse soft water\npanel limits"
    first, second = (
        Chunk(chunk_id=f"doc:1:{start}-{end}", doc_id="doc", file_name="a.pdf", page_number=1,
              page_label="1", start=start, end=end, text=page[start:end])
        for start, end in [(0, 29), (15, 42)])
    assert {hit.chunk for hit in BM25Index([first, second]).search("soft water")} == {first, second}


def test_word_order_and_repeats_in_the_question_change_nothing():
    index = BM25Index(HAND_CHUNKS)
    assert index.search("panel cable roof") == index.search("Roof, cable, panel, panel!")


# ---- nothing to find ---------------------------------------------------------------------

@pytest.mark.parametrize("question", ["How is it?", "", "???"])
def test_a_question_without_search_terms_finds_nothing(question):
    index = BM25Index(make_chunks("This is how it works: how, is, it.", "panel"))
    assert index.search(question) == []


def test_terms_that_are_in_no_chunk_find_nothing():
    index = BM25Index(make_chunks("What is the inspection date of the panel?"))
    assert index.search("What is the warranty period?") == []


@pytest.mark.parametrize("texts", [[], ["the", "is it"]])
def test_an_index_without_terms_finds_nothing(texts):
    assert BM25Index(make_chunks(*texts)).search("panel") == []


# ---- invalid settings --------------------------------------------------------------------

def test_invalid_settings_are_rejected():
    with pytest.raises(ValueError, match="k1"):
        BM25Index([], k1=-0.1)
    with pytest.raises(ValueError, match="b must"):
        BM25Index([], b=1.1)
    with pytest.raises(ValueError, match="top_k"):
        BM25Index([]).search("panel", top_k=0)


# ---- search command ----------------------------------------------------------------------

def test_cli_shows_source_points_and_matching_lines(capsys):
    assert main([str(GOLDEN), "How many modules were inspected?"]) == 0
    out = capsys.readouterr().out

    assert "Search terms: many, modules, inspected" in out
    assert "[1] 01_text_manual.pdf page 1 (label 1), score 4.20" in out
    assert "modules 2.37 + inspected 1.83" in out     # most points first
    assert "  | Modules inspected 32\n" in out
    assert "System capacity" not in out               # a line without any search term
    assert "[2] 03_report_front_matter.pdf page 5 (label 2)" in out


def test_cli_top_k_limits_the_hits(capsys):
    assert main([str(GOLDEN), "document", "--top-k", "1"]) == 0
    out = capsys.readouterr().out
    assert "[1]" in out and "[2]" not in out


@pytest.mark.parametrize("question, message", [
    ("How is it?", "The question has no searchable words."),
    ("What is the warranty period?", "Search terms: warranty, period\nNo matching chunks."),
])
def test_cli_says_why_nothing_was_found(capsys, question, message):
    assert main([str(GOLDEN), question]) == 0   # the search worked; it found nothing
    assert capsys.readouterr().out.strip() == message


def test_cli_unreadable_corpus_exits_1(tmp_path, capsys):
    assert main([str(tmp_path), "panel"]) == 1
    assert "Run ingest first" in capsys.readouterr().err


def test_cli_invalid_top_k_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as info:
        main([str(GOLDEN), "panel", "--top-k", "0"])
    assert info.value.code == 2
    assert "--top-k must be at least 1" in capsys.readouterr().err
