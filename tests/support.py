"""Test doubles and helpers shared by the test files.

FakeBackend and ListSink exist because the pipeline receives its collaborators
(dependency injection): a test can script "page 2 fails" in one line instead of
building a broken PDF, and inspect what was committed without reading files.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from research_assistant.ingestion.extractor import PageExtractor, RawPage
from research_assistant.ingestion.ingest import IngestPipeline, IngestSummary
from research_assistant.common.models import Document, Page
from research_assistant.ingestion.pypdf_backend import PypdfBackend
from research_assistant.ingestion.source_files import SourceFile, find_pdfs


# ---- fakes -------------------------------------------------------------------

class FakePdf:
    """An opened fake PDF. Each script item is a RawPage to yield or an exception to raise."""

    def __init__(self, items: list) -> None:
        self._items = items
        self.num_pages = len(items)

    def iter_pages(self) -> Iterator[RawPage]:
        for item in self._items:
            if isinstance(item, BaseException):
                raise item
            yield item


class FakeBackend:
    """Conforms to PdfBackend. `script` maps file name -> list of pages, or an exception
    to raise when opening. Records which files were opened."""

    def __init__(self, script: dict) -> None:
        self.script = script
        self.opened: list[str] = []

    @contextmanager
    def open(self, path: Path) -> Iterator[FakePdf]:
        self.opened.append(path.name)
        entry = self.script[path.name]
        if isinstance(entry, BaseException):
            raise entry
        yield FakePdf(entry)


def page(number: int, text: str = "text", error: str | None = None) -> RawPage:
    return RawPage(page_number=number, label=str(number), text=text, error=error)


class _ListWriter:
    def __init__(self) -> None:
        self.pages: list[Page] = []

    def add(self, page: Page) -> None:
        self.pages.append(page)


class ListSink:
    """Conforms to CorpusSink. Keeps committed records in lists and remembers rollbacks."""

    def __init__(self) -> None:
        self.documents: list[Document] = []
        self.pages: list[Page] = []
        self.rolled_back: list[str] = []

    @contextmanager
    def document(self, doc: Document) -> Iterator[_ListWriter]:
        writer = _ListWriter()
        try:
            yield writer
        except BaseException:
            self.rolled_back.append(doc.file_name)
            raise
        self.documents.append(doc)
        self.pages.extend(writer.pages)


# ---- helpers -----------------------------------------------------------------

def extract(path: Path) -> tuple[Document, list[Page]]:
    """Extract one real PDF with the real backend; returns the document and all its pages."""
    with PageExtractor(PypdfBackend()).open(SourceFile.from_path(path)) as extracted:
        return extracted.document, [item.page for item in extracted.pages()]


def ingest(folder: Path, backend=None) -> tuple[IngestSummary, ListSink]:
    """Run the pipeline over a folder into a ListSink (real backend unless one is given)."""
    sink = ListSink()
    summary = IngestSummary()
    pipeline = IngestPipeline(PageExtractor(backend or PypdfBackend()), sink)
    for outcome in pipeline.run(find_pdfs(folder)):
        summary.record(outcome)
    return summary, sink


def write_files(folder: Path, contents: dict[str, bytes]) -> None:
    """Create files with the given bytes (for fake-backend tests, content only matters for hashing)."""
    for name, data in contents.items():
        (folder / name).write_bytes(data)


def corrupt_pdf(path: Path, old: bytes, new: bytes) -> Path:
    """Replace the first `old` with `new` in a PDF's bytes, to build a specific kind of damage.

    Asserts `old` is present first: if the PDF generator ever changes its output, the test
    fails loudly instead of silently testing an undamaged file.
    """
    data = path.read_bytes()
    assert old in data, f"{old!r} not found in {path.name}; the test PDF changed"
    path.write_bytes(data.replace(old, new, 1))
    return path
