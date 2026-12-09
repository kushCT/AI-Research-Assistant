"""Ingest a folder of PDFs into data/documents.jsonl and data/pages.jsonl.

Usage:
    python -m research_assistant.ingestion.ingest pdfs/            # writes to data/
    python -m research_assistant.ingestion.ingest pdfs/ --out out/

Each run rebuilds the output from scratch, so the output depends only on the
PDFs in the folder (no leftovers from earlier runs).

Structure:
- IngestPipeline: runs each file through hash -> duplicate check -> extract -> save,
  and yields one outcome per file (Ingested, Duplicate or Failed).
- IngestSummary + format_report: turn outcomes into the console report.
- main: the composition root, the one place that picks the real implementations
  (PypdfBackend, JsonlCorpusWriter) and connects them.
"""

import argparse
import logging
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from research_assistant.storage.corpus_writer import CorpusSink, JsonlCorpusWriter
from research_assistant.ingestion.errors import FailureReason, PdfExtractionError, describe_failure
from research_assistant.ingestion.extractor import PageExtractor
from research_assistant.common.models import Document
from research_assistant.ingestion.pypdf_backend import PypdfBackend
from research_assistant.ingestion.source_files import SourceFile, find_pdfs


# ---- outcomes: what happened to one file -------------------------------------

@dataclass(frozen=True)
class Ingested:
    document: Document
    empty_pages: tuple[int, ...]    # page numbers with no text and no extraction error
    failed_pages: tuple[int, ...]   # page numbers whose text extraction raised


@dataclass(frozen=True)
class Duplicate:
    file_name: str
    kept_file_name: str             # the earlier file with identical bytes


@dataclass(frozen=True)
class Failed:
    file_name: str
    reason: FailureReason
    detail: str

    @property
    def message(self) -> str:
        return describe_failure(self.file_name, self.reason, self.detail)


FileOutcome = Ingested | Duplicate | Failed


# ---- pipeline ----------------------------------------------------------------

class IngestPipeline:
    """Runs files through the ingest steps. Collaborators are injected, so tests can
    pass a fake backend (inside the extractor) and an in-memory sink."""

    def __init__(self, extractor: PageExtractor, sink: CorpusSink) -> None:
        self._extractor = extractor
        self._sink = sink

    def run(self, paths: Iterable[Path]) -> Iterator[FileOutcome]:
        """Yield one outcome per path, in order. A generator: nothing happens until iterated.

        Per-file problems become Failed outcomes; unexpected exceptions (bugs) propagate.
        Duplicate tracking belongs to this run only, so calling run() again starts fresh.
        """
        kept: dict[str, str] = {}  # doc_id -> file name that was kept, in this run
        for path in paths:
            yield self._ingest_one(Path(path), kept)

    def _ingest_one(self, path: Path, kept: dict[str, str]) -> FileOutcome:
        # Hash first: cheap, and all we need to spot a duplicate without parsing it.
        try:
            source = SourceFile.from_path(path)
        except OSError as e:
            return Failed(path.name, FailureReason.UNREADABLE_FILE, str(e))
        if source.doc_id in kept:
            return Duplicate(source.file_name, kept[source.doc_id])

        empty_pages: list[int] = []
        failed_pages: list[int] = []
        try:
            with self._extractor.open(source) as extracted, \
                 self._sink.document(extracted.document) as writer:
                for item in extracted.pages():
                    writer.add(item.page)
                    if item.error is not None:
                        failed_pages.append(item.page.page_number)
                    elif not item.page.text:
                        empty_pages.append(item.page.page_number)
        except PdfExtractionError as e:  # the sink has already dropped this document
            return Failed(source.file_name, e.reason, e.detail)

        # Only after a successful commit: a file that failed must not make a later
        # identical copy count as a duplicate.
        kept[source.doc_id] = source.file_name
        return Ingested(extracted.document, tuple(empty_pages), tuple(failed_pages))


# ---- report ------------------------------------------------------------------

class IngestSummary:
    """Collects outcomes for the report. Holds only small records, never page text."""

    def __init__(self) -> None:
        self.ingested: list[Ingested] = []
        self.duplicates: list[Duplicate] = []
        self.failures: list[Failed] = []

    def record(self, outcome: FileOutcome) -> None:
        match outcome:
            case Ingested():
                self.ingested.append(outcome)
            case Duplicate():
                self.duplicates.append(outcome)
            case Failed():
                self.failures.append(outcome)
            case _:  # a new outcome type must be handled here, not silently dropped
                raise TypeError(f"unknown outcome type: {type(outcome).__name__}")

    @property
    def total_pages(self) -> int:
        return sum(i.document.num_pages for i in self.ingested)


def format_report(summary: IngestSummary) -> str:
    lines = [f"Ingested {len(summary.ingested)} documents, {summary.total_pages} pages."]
    for item in summary.ingested:
        lines.append(f"  {item.document.file_name}: {item.document.num_pages} pages")

    # Two different problems, so two headings: an empty page has no text layer (blank or
    # scanned); a failed page raised during extraction and may well contain text.
    no_text = [(item.document.file_name, n) for item in summary.ingested for n in item.empty_pages]
    if no_text:
        lines.append(f"Warning: {len(no_text)} pages have no text "
                     "(scanned images need OCR; blank pages are harmless):")
        lines += [f"  {file_name} page {number}" for file_name, number in no_text]
    failed = [(item.document.file_name, n) for item in summary.ingested for n in item.failed_pages]
    if failed:
        lines.append(f"Warning: {len(failed)} pages failed to extract "
                     "(an error, not a blank or scanned page; stored with empty text):")
        lines += [f"  {file_name} page {number}" for file_name, number in failed]
    if summary.duplicates:
        lines.append("Skipped duplicates (same content):")
        lines += [f"  {d.file_name} = {d.kept_file_name}" for d in summary.duplicates]
    if summary.failures:
        lines.append("Failed:")
        lines += [f"  {f.message}" for f in summary.failures]
    return "\n".join(lines)


# ---- CLI (composition root) --------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract text from PDFs, page by page.")
    parser.add_argument("folder", type=Path, help="folder containing .pdf files")
    parser.add_argument("--out", type=Path, default=Path("data"), help="output folder (default: data/)")
    args = parser.parse_args(argv)

    # pypdf logs low-level parser warnings ("EOF marker not found") for broken files.
    # We already report failures ourselves, so keep the CLI output to our report only.
    logging.getLogger("pypdf").setLevel(logging.ERROR)

    if not args.folder.is_dir():
        print(f"Not a folder: {args.folder}", file=sys.stderr)
        return 2

    summary = IngestSummary()
    with JsonlCorpusWriter(args.out) as sink:   # writes the files when the block ends
        pipeline = IngestPipeline(PageExtractor(PypdfBackend()), sink)
        for outcome in pipeline.run(find_pdfs(args.folder)):
            summary.record(outcome)

    print(format_report(summary))
    if not summary.ingested:
        print(f"No readable PDFs in {args.folder}/ - nothing written.", file=sys.stderr)
        return 1
    print(f"Wrote {args.out}/documents.jsonl and {args.out}/pages.jsonl")
    return 0


if __name__ == "__main__":
    sys.exit(main())
