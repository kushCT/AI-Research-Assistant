"""JsonlCorpusWriter: the unit-of-work contract and when files are written (Phase 1 behaviour)."""

import json

import pytest

from research_assistant.corpus_writer import JsonlCorpusWriter
from research_assistant.models import Document, Page


def _doc(name: str) -> Document:
    return Document(doc_id=f"id-{name}", file_name=name, num_pages=1)


def _page(name: str) -> Page:
    return Page(doc_id=f"id-{name}", file_name=name, page_number=1, page_label="1", text="t")


def _lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_committed_documents_are_written(tmp_path):
    with JsonlCorpusWriter(tmp_path) as sink:
        with sink.document(_doc("a.pdf")) as writer:
            writer.add(_page("a.pdf"))

    assert [d["file_name"] for d in _lines(tmp_path / "documents.jsonl")] == ["a.pdf"]
    assert [p["file_name"] for p in _lines(tmp_path / "pages.jsonl")] == ["a.pdf"]


def test_document_that_raises_is_dropped(tmp_path):
    with JsonlCorpusWriter(tmp_path) as sink:
        with pytest.raises(ValueError):
            with sink.document(_doc("bad.pdf")) as writer:
                writer.add(_page("bad.pdf"))
                raise ValueError("failed after one page")
        with sink.document(_doc("good.pdf")) as writer:
            writer.add(_page("good.pdf"))

    assert [d["file_name"] for d in _lines(tmp_path / "documents.jsonl")] == ["good.pdf"]
    assert [p["file_name"] for p in _lines(tmp_path / "pages.jsonl")] == ["good.pdf"]


def test_nothing_written_when_no_document_committed(tmp_path):
    out = tmp_path / "data"
    with JsonlCorpusWriter(out):
        pass
    assert not out.exists()


def test_nothing_written_when_run_raises(tmp_path):
    out = tmp_path / "data"
    with pytest.raises(RuntimeError):
        with JsonlCorpusWriter(out) as sink:
            with sink.document(_doc("a.pdf")) as writer:
                writer.add(_page("a.pdf"))
            raise RuntimeError("crash after a document was committed")
    assert not out.exists()
