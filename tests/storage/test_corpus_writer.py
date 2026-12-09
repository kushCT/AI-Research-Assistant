"""JsonlCorpusWriter: the unit-of-work contract, when files are written, and safe publishing."""

import json
import os

import pytest

from research_assistant.storage import corpus_writer
from research_assistant.storage.corpus_writer import JsonlCorpusWriter
from research_assistant.common.models import Document, Page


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


# ---- safe publishing: temp files + os.replace ---------------------------------

def _write_run(out, *names):
    """One complete, successful run that commits the given documents."""
    with JsonlCorpusWriter(out) as sink:
        for name in names:
            with sink.document(_doc(name)) as writer:
                writer.add(_page(name))


def _snapshot(out):
    return {p.name: p.read_bytes() for p in out.iterdir()}


def test_successful_write_leaves_no_temp_files(tmp_path):
    _write_run(tmp_path, "a.pdf")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["documents.jsonl", "pages.jsonl"]


def test_old_output_survives_a_failed_write(tmp_path):
    _write_run(tmp_path, "old.pdf")
    before = _snapshot(tmp_path)

    # The second page can't be turned into JSON, so writing pages fails partway
    # through, after the documents file has already been written in full.
    unserializable = Page(doc_id="id-new.pdf", file_name="new.pdf", page_number=2,
                          page_label="2", text=object())
    with pytest.raises(TypeError):
        with JsonlCorpusWriter(tmp_path) as sink:
            with sink.document(_doc("new.pdf")) as writer:
                writer.add(_page("new.pdf"))
                writer.add(unserializable)

    assert _snapshot(tmp_path) == before   # same files, same bytes, no temp files left


def test_failure_between_the_two_replacements_leaves_files_inconsistent(tmp_path, monkeypatch):
    """Documents a KNOWN LIMITATION (LLD D-6), not a guarantee: each file is replaced
    atomically, but the pair is not one transaction. If the second replacement fails,
    the first can't be undone, so pages.jsonl is new while documents.jsonl is old."""
    _write_run(tmp_path, "old.pdf")

    real_replace = os.replace
    calls = []

    def replace_failing_second_time(src, dst):
        calls.append(dst)
        if len(calls) == 2:
            raise OSError("simulated failure between the two replacements")
        real_replace(src, dst)

    monkeypatch.setattr(corpus_writer.os, "replace", replace_failing_second_time)
    with pytest.raises(OSError):
        _write_run(tmp_path, "new.pdf")

    assert [p["file_name"] for p in _lines(tmp_path / "pages.jsonl")] == ["new.pdf"]
    assert [d["file_name"] for d in _lines(tmp_path / "documents.jsonl")] == ["old.pdf"]
    # Even here, the leftover temp file is cleaned up.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["documents.jsonl", "pages.jsonl"]
