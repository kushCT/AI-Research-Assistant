"""Retrieval metrics: worked out by hand on rankings, then end to end on a small dataset."""

import json
from dataclasses import asdict

import pytest

from research_assistant.evaluation import retrieval
from research_assistant.evaluation.dataset import load_dataset
from research_assistant.evaluation.retrieval import Ranking, Settings, mean, rank_sources
from research_assistant.retrieval.chunking import chunk_corpus
from research_assistant.retrieval.search import BM25Index

# Four sources: found first, third and sixth, and one that is never found.
RANKING = Ranking("Q", ranks=(3, 1, None, 6), words=(300, 100, None, 600))


# ---- the metrics -------------------------------------------------------------------------

def test_recall_at_k_is_the_share_of_sources_in_the_top_k():
    assert [RANKING.recall_at(k) for k in (1, 2, 3, 5, 6, 100)] == [0.25, 0.25, 0.5, 0.5, 0.75, 0.75]


def test_recall_within_words_counts_whole_chunks_only():
    assert [RANKING.recall_within(words) for words in (99, 100, 299, 300, 600)] == [0, 0.25, 0.25, 0.5, 0.75]


def test_reciprocal_rank_looks_only_at_the_first_source():
    assert RANKING.reciprocal_rank() == 1
    assert Ranking("Q", (4, 2), (9, 9)).reciprocal_rank() == 0.5
    assert Ranking("Q", (None,), (None,)).reciprocal_rank() == 0


def test_mean_gives_every_question_the_same_weight():
    one_source = Ranking("R", (None,), (None,))
    assert mean([RANKING, one_source], lambda r: r.recall_at(100)) == 0.375   # (0.75 + 0) / 2, not 3 / 5


# ---- ranking sources ---------------------------------------------------------------------

def test_ranks_follow_search_and_questions_without_sources_are_left_out(corpus, truth, write_dataset):
    dataset = load_dataset(write_dataset(truth), corpus)
    pump, tank = (len(page.text.split()) for page in corpus.pages)

    assert rank_sources(dataset.questions, corpus.pages, Settings()) == [
        Ranking("P-1", ranks=(1,), words=(pump,)),
        Ranking("P-2", ranks=(1, 2), words=(pump, pump + tank))]


def test_a_source_split_between_chunks_is_not_found(corpus, truth, write_dataset):
    dataset = load_dataset(write_dataset(truth), corpus)
    small = Settings(max_words=6, overlap_lines=0)   # cuts "fan-" / "out brush." apart
    _, filter_brush = rank_sources(dataset.questions, corpus.pages, small)
    assert filter_brush.ranks[0] is None
    assert filter_brush.ranks[1] is not None


def test_the_default_settings_are_the_applications(corpus):
    settings = Settings()
    assert chunk_corpus(corpus.pages) == chunk_corpus(corpus.pages, settings.max_words, settings.overlap_lines)
    chunks = chunk_corpus(corpus.pages, max_words=6)
    question = "Tell me about the filter brush"
    assert BM25Index(chunks).search(question) == BM25Index(chunks, settings.k1, settings.b).search(question)


# ---- the command -------------------------------------------------------------------------

@pytest.fixture
def run(corpus, truth, write_dataset, tmp_path):
    """run(*options) -> exit code of the command on the small dataset."""
    data = tmp_path / "data"
    data.mkdir()
    for name, records in (("documents", corpus.documents), ("pages", corpus.pages)):
        (data / f"{name}.jsonl").write_text("".join(json.dumps(asdict(r)) + "\n" for r in records))
    folder = write_dataset(truth)
    return lambda *options: retrieval.main([str(folder), str(data), *options])


def test_without_options_it_shows_every_rank_for_todays_settings(run, capsys):
    assert run() == 0
    out = capsys.readouterr().out
    assert out.startswith("pumps, version 3: 2 questions with sources, 1 without (not measured here)\n")
    assert "  P-1: 1\n  P-2: 1 2\n" in out
    assert "   250       1   1.5  0.75 |  0.75  1.00  1.00  1.00     2/2  1.00     1.00\n" in out


def test_other_settings_are_compared_with_todays(run, capsys):
    assert run("--max-words", "6", "250", "--overlap-lines", "0", "1") == 0
    out = capsys.readouterr().out
    rows = [line.split()[:2] for line in out.splitlines() if " | " in line and "R@1" not in line]
    assert rows == [["250", "1"], ["6", "0"], ["6", "1"], ["250", "0"]]   # today's first, and only once
    assert "within 1100 words: better none; worse P-2\n" in out


def test_the_same_run_prints_the_same_text(run, capsys):
    run("--max-words", "6", "20")
    first = capsys.readouterr().out
    run("--max-words", "6", "20")
    assert capsys.readouterr().out == first


@pytest.mark.parametrize("options", [["--max-words", "0"], ["--b", "2"], ["--words", "0"]])
def test_a_setting_out_of_range_is_a_usage_error(run, options):
    with pytest.raises(SystemExit) as info:
        run(*options)
    assert info.value.code == 2


def test_a_dataset_that_cannot_be_used_exits_1(run, truth, write_dataset, capsys):
    truth["documents"][0]["doc_id"] = "edited"
    write_dataset(truth)
    assert run() == 1
    assert "not written for the ingested PDFs" in capsys.readouterr().err


def test_a_dataset_without_any_source_exits_1(run, truth, write_dataset, capsys):
    truth["answers"] = truth["answers"][2:]
    write_dataset(truth)
    assert run() == 1
    assert "nothing to find" in capsys.readouterr().err
