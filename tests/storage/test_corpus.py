"""load_corpus: reading documents.jsonl + pages.jsonl back, and refusing files that disagree."""

import json
import os
from pathlib import Path

import pytest

from research_assistant.storage import corpus_writer
from research_assistant.storage.corpus import CorpusError, load_corpus
from research_assistant.storage.corpus_writer import JsonlCorpusWriter
from research_assistant.common.models import Document, Page

GOLDEN = Path(__file__).resolve().parents[1] / "golden"


def _doc(name: str, num_pages: int = 1) -> Document:
    return Document(doc_id=f"id-{name}", file_name=name, num_pages=num_pages)


def _page(name: str, number: int = 1, text: str = "t") -> Page:
    return Page(doc_id=f"id-{name}", file_name=name, page_number=number,
                page_label=str(number), text=text)


def _write(out, documents: list[Document], pages: list[Page]) -> None:
    """Write the two files directly (not through the writer), to build broken corpora."""
    out.mkdir(parents=True, exist_ok=True)
    for name, records in (("documents.jsonl", documents), ("pages.jsonl", pages)):
        lines = [json.dumps(r.__dict__, ensure_ascii=False, sort_keys=True) for r in records]
        (out / name).write_text("".join(line + "\n" for line in lines), encoding="utf-8")


# ---- happy paths ----------------------------------------------------------------

def test_loads_real_ingest_output():
    # The golden files are real output of ingesting pdfs/ (4 documents, 12 pages).
    corpus = load_corpus(GOLDEN)

    assert [d.file_name for d in corpus.documents] == [
        "01_text_manual.pdf", "02_two_column_paper.pdf",
        "03_report_front_matter.pdf", "04_scanned_image_only.pdf",
    ]
    assert len(corpus.pages) == 12
    assert [(p.page_number, p.page_label) for p in corpus.pages if p.file_name.startswith("03")][:4] == [
        (1, "i"), (2, "ii"), (3, "iii"), (4, "1"),
    ]


def test_round_trip_through_the_writer(tmp_path):
    documents = [_doc("a.pdf", 2), _doc("b.pdf", 1)]
    pages = [_page("a.pdf", 1, "first"), _page("a.pdf", 2, ""), _page("b.pdf", 1, "Ünïcode – “quotes”")]
    with JsonlCorpusWriter(tmp_path) as sink:
        for doc in documents:
            with sink.document(doc) as writer:
                for p in pages:
                    if p.doc_id == doc.doc_id:
                        writer.add(p)

    corpus = load_corpus(tmp_path)

    assert corpus.documents == tuple(documents)
    assert corpus.pages == tuple(pages)


def test_line_separator_inside_text_does_not_split_a_record(tmp_path):
    # ensure_ascii=False writes U+2028 raw inside the JSON string; str.splitlines() would
    # treat it as a line break and cut the record in half. Only "\n" ends a record.
    page = _page("a.pdf", 1, "before after")
    _write(tmp_path, [_doc("a.pdf")], [page])

    assert load_corpus(tmp_path).pages == (page,)


# ---- missing or malformed files ---------------------------------------------------

def test_missing_files_say_run_ingest(tmp_path):
    with pytest.raises(CorpusError, match="documents.jsonl.*Run ingest first"):
        load_corpus(tmp_path)


def test_invalid_json_names_file_and_line(tmp_path):
    _write(tmp_path, [_doc("a.pdf")], [_page("a.pdf")])
    with (tmp_path / "pages.jsonl").open("a", encoding="utf-8") as f:
        f.write("{not json\n")

    with pytest.raises(CorpusError, match="pages.jsonl line 2: not valid JSON"):
        load_corpus(tmp_path)


def test_wrong_fields_name_file_and_line(tmp_path):
    _write(tmp_path, [_doc("a.pdf")], [_page("a.pdf")])
    (tmp_path / "documents.jsonl").write_text('{"doc_id": "id-a.pdf", "file_name": "a.pdf"}\n')

    with pytest.raises(CorpusError, match="documents.jsonl line 1: expected fields"):
        load_corpus(tmp_path)


def test_no_documents_is_an_error(tmp_path):
    _write(tmp_path, [], [])
    with pytest.raises(CorpusError, match="no documents"):
        load_corpus(tmp_path)


# ---- files that disagree ------------------------------------------------------------

def test_document_listed_twice(tmp_path):
    _write(tmp_path, [_doc("a.pdf"), _doc("a.pdf")], [_page("a.pdf")])
    with pytest.raises(CorpusError, match="listed twice.*Re-run ingest"):
        load_corpus(tmp_path)


def test_page_of_unknown_document(tmp_path):
    _write(tmp_path, [_doc("a.pdf")], [_page("a.pdf"), _page("b.pdf")])
    with pytest.raises(CorpusError, match="b.pdf.*no document"):
        load_corpus(tmp_path)


def test_page_file_name_differs_from_its_document(tmp_path):
    # Same bytes renamed between two runs: same doc_id, different file name.
    _write(tmp_path, [_doc("a.pdf")], [Page("id-a.pdf", "renamed.pdf", 1, "1", "t")])
    with pytest.raises(CorpusError, match="renamed.pdf.*a.pdf"):
        load_corpus(tmp_path)


@pytest.mark.parametrize("numbers", [[1], [1, 1, 2], [1, 3], [2, 1], [1, 2, 3, 4]])
def test_pages_must_be_exactly_one_to_num_pages_in_order(tmp_path, numbers):
    # num_pages = 3: missing, duplicate, gap, out of order, too many.
    pages = [_page("a.pdf", n) for n in numbers]
    _write(tmp_path, [_doc("a.pdf", 3)], pages)
    with pytest.raises(CorpusError, match=r"a.pdf: expected pages 1\.\.3"):
        load_corpus(tmp_path)


def test_detects_the_two_file_gap_left_by_the_writer(tmp_path, monkeypatch):
    # LLD D-6, end to end: the writer's second replacement fails, leaving new pages with
    # old documents (see test_corpus_writer.py). The loader must refuse that state.
    with JsonlCorpusWriter(tmp_path) as sink:
        with sink.document(_doc("old.pdf")) as writer:
            writer.add(_page("old.pdf"))

    real_replace, calls = os.replace, []

    def replace_failing_second_time(src, dst):
        calls.append(dst)
        if len(calls) == 2:
            raise OSError("simulated failure between the two replacements")
        real_replace(src, dst)

    monkeypatch.setattr(corpus_writer.os, "replace", replace_failing_second_time)
    with pytest.raises(OSError):
        with JsonlCorpusWriter(tmp_path) as sink:
            with sink.document(_doc("new.pdf")) as writer:
                writer.add(_page("new.pdf"))
    monkeypatch.undo()

    with pytest.raises(CorpusError, match="Re-run ingest"):
        load_corpus(tmp_path)
