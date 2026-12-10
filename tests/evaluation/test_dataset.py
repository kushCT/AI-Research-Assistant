"""load_dataset: finds every quote, and refuses a dataset that doesn't fit the PDFs."""

import re
from dataclasses import replace
from pathlib import Path

import pytest

import research_assistant
from research_assistant.evaluation.dataset import DatasetError, load_dataset


def test_loads_the_questions_and_where_their_answers_are(corpus, truth, write_dataset):
    dataset = load_dataset(write_dataset(truth), corpus)

    assert (dataset.name, dataset.version) == ("pumps", 3)
    assert [(q.id, len(q.sources)) for q in dataset.questions] == [("P-1", 1), ("P-2", 2), ("P-3", 0)]
    text = {page.doc_id: page.text for page in corpus.pages}
    found = [text[s.doc_id][s.start:s.end] for q in dataset.questions for s in q.sources]
    # As on the page: the quotes had other spacing, and no line break in "fan-out".
    assert found == ["pump runs for nine hours", "filter with a fan-\nout brush.", "The filter is blue."]
    assert found == [s.text for q in dataset.questions for s in q.sources]
    assert dataset.questions[0].expected_answer == "Nine hours."
    assert dataset.questions[2].notes == ("No price is given.", "Note on P-3.")


@pytest.mark.parametrize("quote", ["pump runs for ten hours", "", "The"])   # wrong, empty, on the page twice
def test_a_quote_that_is_not_there_exactly_once_is_refused(corpus, truth, write_dataset, quote):
    truth["answers"][0]["sources"][0]["quote"] = quote
    if quote == "The":
        truth["answers"][0]["sources"][0]["file_name"] = "tank.pdf"
    with pytest.raises(DatasetError, match="P-1: a quote is not exactly once on"):
        load_dataset(write_dataset(truth), corpus)


def test_an_empty_quote_on_a_page_without_text_is_refused(corpus, truth, write_dataset):
    scanned = replace(corpus, pages=(replace(corpus.pages[0], text=""), corpus.pages[1]))
    truth["answers"][0]["sources"][0]["quote"] = ""
    with pytest.raises(DatasetError, match="P-1: a quote is not exactly once on"):
        load_dataset(write_dataset(truth), scanned)


def test_a_quote_on_another_page_is_refused(corpus, truth, write_dataset):
    truth["answers"][0]["sources"][0]["page_number"] = 2
    with pytest.raises(DatasetError, match="pump.pdf, page 2"):
        load_dataset(write_dataset(truth), corpus)


@pytest.mark.parametrize("change", [
    lambda documents: documents[0].update(doc_id="edited"),                            # another version of the PDF
    lambda documents: documents.pop(0),                                                # ingested, not in the dataset
    lambda documents: documents.append({"file_name": "pump.pdf", "doc_id": "extra"}),  # in the dataset, not ingested
])
def test_other_pdfs_than_the_ingested_ones_are_refused(corpus, truth, write_dataset, change):
    change(truth["documents"])
    with pytest.raises(DatasetError, match="not written for the ingested PDFs. Different: pump.pdf"):
        load_dataset(write_dataset(truth), corpus)


@pytest.mark.parametrize("index, support", [(0, "not_answered"), (2, "fully_supported")])
def test_support_must_agree_with_the_sources(corpus, truth, write_dataset, index, support):
    truth["answers"][index]["support"] = support
    with pytest.raises(DatasetError, match="support is"):
        load_dataset(write_dataset(truth), corpus)


def test_the_two_files_must_have_the_same_questions(corpus, truth, write_dataset):
    folder = write_dataset(truth, questions=[{"id": "P-1", "question": "Something else?"}])
    with pytest.raises(DatasetError, match="same questions"):
        load_dataset(folder, corpus)


def test_ids_must_be_unique(corpus, truth, write_dataset):
    truth["answers"][1]["id"] = "P-1"
    with pytest.raises(DatasetError, match="same id"):
        load_dataset(write_dataset(truth), corpus)


def test_missing_and_malformed_files_are_reported(corpus, truth, write_dataset, tmp_path):
    with pytest.raises(DatasetError, match="questions.json not found"):
        load_dataset(tmp_path, corpus)
    folder = write_dataset(truth)
    (folder / "ground_truth.json").write_text("{")
    with pytest.raises(DatasetError, match="not valid JSON"):
        load_dataset(folder, corpus)
    del truth["answers"][0]["sources"]
    with pytest.raises(DatasetError, match="expected format.*sources"):
        load_dataset(write_dataset(truth), corpus)


def test_the_application_never_imports_evaluation():
    package = Path(research_assistant.__file__).parent
    modules = [path for path in package.rglob("*.py") if path.parent.name != "evaluation"]
    assert len(modules) > 10   # the search below did look at something
    assert [path.name for path in modules
            if re.search(r"^\s*(from|import) .*\bevaluation\b", path.read_text(), re.MULTILINE)] == []
