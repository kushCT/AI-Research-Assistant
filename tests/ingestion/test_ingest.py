"""Ingesting real PDFs end to end, plus the CLI. Same cases as before Phase 1,
rewritten against IngestPipeline (via support.ingest) instead of the removed ingest_folder."""

import json
import os

import pytest
from support import FakeBackend, corrupt_pdf, ingest, page

from research_assistant.ingestion.errors import FailureReason
from research_assistant.ingestion.ingest import format_report, main


def test_ingests_all_pdfs_in_name_order(make_pdf, tmp_path):
    make_pdf("b.pdf", ["Second file."])
    make_pdf("a.pdf", ["First file.", "More."])
    (tmp_path / "notes.txt").write_text("ignored, not a pdf")

    summary, sink = ingest(tmp_path)

    assert [d.file_name for d in sink.documents] == ["a.pdf", "b.pdf"]
    assert [(p.file_name, p.page_number) for p in sink.pages] == [("a.pdf", 1), ("a.pdf", 2), ("b.pdf", 1)]
    assert summary.total_pages == 3


def test_bad_file_is_reported_and_others_still_ingested(make_pdf, tmp_path):
    make_pdf("good.pdf", ["Fine."])
    (tmp_path / "bad.pdf").write_text("not a pdf")

    summary, sink = ingest(tmp_path)

    assert [d.file_name for d in sink.documents] == ["good.pdf"]
    assert len(summary.failures) == 1 and "bad.pdf" in summary.failures[0].message
    assert summary.failures[0].reason is FailureReason.NOT_A_PDF


def test_broken_page_list_is_reported_and_others_still_ingested(make_pdf, tmp_path):
    # Bug 6, end to end with real PDFs: one broken file must not stop the run.
    make_pdf("good.pdf", ["Fine."])
    corrupt_pdf(make_pdf("broken.pdf", ["Text."]), b"/Kids [", b"/Kids 99 0 R [")

    summary, sink = ingest(tmp_path)

    assert [d.file_name for d in sink.documents] == ["good.pdf"]
    assert [(f.file_name, f.reason) for f in summary.failures] == [("broken.pdf", FailureReason.NOT_A_PDF)]


def test_duplicate_content_is_skipped(make_pdf, tmp_path):
    original = make_pdf("report.pdf", ["Same."])
    (tmp_path / "report-copy.pdf").write_bytes(original.read_bytes())

    summary, sink = ingest(tmp_path)

    assert [d.file_name for d in sink.documents] == ["report-copy.pdf"]  # first by name wins
    assert [(d.file_name, d.kept_file_name) for d in summary.duplicates] == [("report.pdf", "report-copy.pdf")]
    assert len(sink.pages) == 1


def test_duplicate_is_detected_before_extraction(make_pdf, tmp_path):
    original = make_pdf("report.pdf", ["Same."])
    (tmp_path / "report-copy.pdf").write_bytes(original.read_bytes())
    # Before Phase 1 this needed monkeypatch; now the backend is injected, so a fake records opens.
    backend = FakeBackend({"report-copy.pdf": [page(1)], "report.pdf": [page(1)]})

    summary, _ = ingest(tmp_path, backend=backend)

    assert backend.opened == ["report-copy.pdf"]  # the duplicate was never opened
    assert [d.file_name for d in summary.duplicates] == ["report.pdf"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
def test_unreadable_file_is_reported_and_others_still_ingested(make_pdf, tmp_path):
    make_pdf("good.pdf", ["Fine."])
    locked = make_pdf("locked.pdf", ["Secret."])
    locked.chmod(0o000)
    try:
        summary, sink = ingest(tmp_path)
    finally:
        locked.chmod(0o644)  # let pytest clean up tmp_path

    assert [d.file_name for d in sink.documents] == ["good.pdf"]
    assert len(summary.failures) == 1 and "locked.pdf" in summary.failures[0].message
    assert summary.failures[0].reason is FailureReason.UNREADABLE_FILE


def test_empty_pages_are_listed_in_report(make_pdf, tmp_path):
    make_pdf("scan.pdf", ["Text.", ""])
    summary, _ = ingest(tmp_path)

    assert summary.ingested[0].empty_pages == (2,)
    assert "scan.pdf page 2" in format_report(summary)


def test_cli_writes_jsonl(make_pdf, tmp_path):
    pdfs = tmp_path / "pdfs"
    pdfs.mkdir()
    make_pdf("guide.pdf", ["Clean twice a year.", "Inspect monthly."], folder=pdfs)
    out = tmp_path / "data"

    assert main([str(pdfs), "--out", str(out)]) == 0

    pages = [json.loads(line) for line in (out / "pages.jsonl").read_text().splitlines()]
    docs = [json.loads(line) for line in (out / "documents.jsonl").read_text().splitlines()]
    assert len(docs) == 1 and docs[0]["num_pages"] == 2
    assert [p["page_number"] for p in pages] == [1, 2]
    assert set(pages[0]) == {"doc_id", "file_name", "page_number", "page_label", "text"}


def test_cli_output_is_byte_identical_across_runs(make_pdf, tmp_path):
    pdfs = tmp_path / "pdfs"
    pdfs.mkdir()
    make_pdf("guide.pdf", ["Clean twice a year."], folder=pdfs)

    main([str(pdfs), "--out", str(tmp_path / "run1")])
    main([str(pdfs), "--out", str(tmp_path / "run2")])

    assert (tmp_path / "run1/pages.jsonl").read_bytes() == (tmp_path / "run2/pages.jsonl").read_bytes()


def test_cli_empty_folder_writes_nothing(tmp_path):
    out = tmp_path / "data"
    assert main([str(tmp_path), "--out", str(out)]) == 1
    assert not out.exists()


def test_cli_missing_folder(tmp_path):
    assert main([str(tmp_path / "nope")]) == 2
