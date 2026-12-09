"""IngestPipeline behaviour with a fake backend and an in-memory sink: no real PDFs.

These cases were impractical before Phase 1 (pypdf was hard-wired), and they pin down
the pipeline's contract: one outcome per file, nothing partial committed, duplicates
decided only by committed documents, laziness, and bugs not disguised as file failures.
"""

import pytest
from support import FakeBackend, ListSink, ingest, page, write_files

from research_assistant.ingestion.errors import FailureReason, PdfExtractionError
from research_assistant.ingestion.extractor import PageExtractor
from research_assistant.ingestion.ingest import (
    Duplicate,
    Failed,
    Ingested,
    IngestPipeline,
    IngestSummary,
    format_report,
)
from research_assistant.ingestion.source_files import find_pdfs


def test_one_outcome_per_file_in_order(tmp_path):
    write_files(tmp_path, {"a.pdf": b"A", "b.pdf": b"A", "c.pdf": b"C"})
    backend = FakeBackend({
        "a.pdf": [page(1)],
        "c.pdf": PdfExtractionError(FailureReason.NOT_A_PDF, "c.pdf", "garbage"),
    })
    pipeline = IngestPipeline(PageExtractor(backend), ListSink())

    outcomes = list(pipeline.run(find_pdfs(tmp_path)))

    assert [type(o) for o in outcomes] == [Ingested, Duplicate, Failed]
    assert outcomes[1] == Duplicate("b.pdf", "a.pdf")
    assert outcomes[2] == Failed("c.pdf", FailureReason.NOT_A_PDF, "garbage")


def test_failure_mid_document_commits_nothing_of_it(tmp_path):
    write_files(tmp_path, {"a.pdf": b"A", "b.pdf": b"B"})
    backend = FakeBackend({
        "a.pdf": [page(1), PdfExtractionError(FailureReason.NOT_A_PDF, "a.pdf", "page 2 broke")],
        "b.pdf": [page(1)],
    })

    summary, sink = ingest(tmp_path, backend=backend)

    assert sink.rolled_back == ["a.pdf"]
    assert [p.file_name for p in sink.pages] == ["b.pdf"]       # no page 1 of a.pdf left behind
    assert [f.file_name for f in summary.failures] == ["a.pdf"]


def test_failed_file_does_not_make_its_copy_a_duplicate(tmp_path):
    # a.pdf and b.pdf have identical bytes; a.pdf fails, so b.pdf must be tried, not skipped.
    write_files(tmp_path, {"a.pdf": b"same", "b.pdf": b"same"})
    error = PdfExtractionError(FailureReason.NOT_A_PDF, "x", "broken")
    backend = FakeBackend({"a.pdf": error, "b.pdf": error})

    summary, _ = ingest(tmp_path, backend=backend)

    assert backend.opened == ["a.pdf", "b.pdf"]
    assert summary.duplicates == []


def test_run_does_nothing_until_iterated(tmp_path):
    write_files(tmp_path, {"a.pdf": b"A"})
    backend = FakeBackend({"a.pdf": [page(1)]})
    sink = ListSink()

    outcomes = IngestPipeline(PageExtractor(backend), sink).run(find_pdfs(tmp_path))
    assert backend.opened == [] and sink.documents == []   # a generator: no work yet

    list(outcomes)
    assert backend.opened == ["a.pdf"] and len(sink.documents) == 1


def test_page_with_extraction_error_is_counted_as_failed_not_empty(tmp_path):
    write_files(tmp_path, {"a.pdf": b"A"})
    backend = FakeBackend({"a.pdf": [page(1), page(2, text=""), page(3, text="", error="KeyError: x")]})

    summary, sink = ingest(tmp_path, backend=backend)

    assert summary.ingested[0].empty_pages == (2,)
    assert summary.ingested[0].failed_pages == (3,)
    assert len(sink.pages) == 3                               # the failed page is still stored, as ""
    # Reported under separate headings: a crashed page is not a blank or scanned one.
    assert format_report(summary) == "\n".join([
        "Ingested 1 documents, 3 pages.",
        "  a.pdf: 3 pages",
        "Warning: 1 pages have no text (scanned images need OCR; blank pages are harmless):",
        "  a.pdf page 2",
        "Warning: 1 pages failed to extract (an error, not a blank or scanned page; stored with empty text):",
        "  a.pdf page 3",
    ])


def test_each_run_starts_with_no_kept_documents(tmp_path):
    # Review finding 1: duplicate tracking must belong to one run, not to the pipeline object.
    # Otherwise a second run reports a.pdf as a duplicate of itself.
    write_files(tmp_path, {"a.pdf": b"A"})
    pipeline = IngestPipeline(PageExtractor(FakeBackend({"a.pdf": [page(1)]})), ListSink())

    first = list(pipeline.run(find_pdfs(tmp_path)))
    second = list(pipeline.run(find_pdfs(tmp_path)))

    assert [type(o) for o in first] == [Ingested]
    assert [type(o) for o in second] == [Ingested]


def test_summary_rejects_unknown_outcome_types():
    # Review finding 3: a new outcome type must not silently vanish from the report.
    with pytest.raises(TypeError, match="unknown outcome"):
        IngestSummary().record("not an outcome")


def test_unexpected_exception_is_not_disguised_as_a_file_failure(tmp_path):
    # A bug in our code must crash loudly, not be reported as "this PDF is broken".
    write_files(tmp_path, {"a.pdf": b"A"})
    backend = FakeBackend({"a.pdf": RuntimeError("bug in our code")})

    with pytest.raises(RuntimeError, match="bug in our code"):
        ingest(tmp_path, backend=backend)
