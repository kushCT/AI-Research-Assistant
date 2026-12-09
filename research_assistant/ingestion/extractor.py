"""Library-neutral extraction: a PDF backend's pages -> our Page records.

This module defines the interface it needs from a PDF library (PdfBackend). It never
imports a PDF library itself: pypdf_backend.py implements the interface. Tests can pass
a fake backend to simulate any failure without building broken PDF files.
"""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from research_assistant.common.models import Document, Page
from research_assistant.ingestion.source_files import SourceFile
from research_assistant.common.text_normalization import normalize_text


@dataclass(frozen=True)
class RawPage:
    """One page as a backend returns it, before normalization.

    `error` is None normally; if extracting this page's text raised, `text` is "" and
    `error` says what happened (so a crashed page isn't mistaken for a blank one).
    """

    page_number: int
    label: str
    text: str
    error: str | None = None


class OpenPdf(Protocol):
    """An opened PDF. Pages are produced lazily, one at a time, in physical order."""

    num_pages: int

    def iter_pages(self) -> Iterator[RawPage]: ...


class PdfBackend(Protocol):
    """Anything that can open a PDF. Must raise only PdfExtractionError for unreadable files."""

    def open(self, path: Path) -> AbstractContextManager[OpenPdf]: ...


@dataclass(frozen=True)
class ExtractedPage:
    """A finished Page plus its extraction error, if any. The error is kept next to the
    page, not inside it, so the stored Page format (and pages.jsonl) doesn't change."""

    page: Page
    error: str | None


class ExtractedDocument:
    """A Document whose pages are produced lazily by pages()."""

    def __init__(self, document: Document, opened: OpenPdf, normalize: Callable[[str], str]) -> None:
        self.document = document
        self._opened = opened
        self._normalize = normalize

    def pages(self) -> Iterator[ExtractedPage]:
        for raw in self._opened.iter_pages():
            page = Page(
                doc_id=self.document.doc_id,
                file_name=self.document.file_name,
                page_number=raw.page_number,
                page_label=raw.label,
                text=self._normalize(raw.text),
            )
            yield ExtractedPage(page=page, error=raw.error)


class PageExtractor:
    """Turns a SourceFile into a Document and its Pages, using an injected PdfBackend."""

    def __init__(self, backend: PdfBackend, normalize: Callable[[str], str] = normalize_text) -> None:
        self._backend = backend
        self._normalize = normalize

    @contextmanager
    def open(self, source: SourceFile) -> Iterator[ExtractedDocument]:
        """Use as `with extractor.open(source) as extracted:`; consume pages inside the block.

        Raises PdfExtractionError if the file can't be read as a PDF.
        """
        with self._backend.open(source.path) as opened:
            document = Document(doc_id=source.doc_id, file_name=source.file_name, num_pages=opened.num_pages)
            yield ExtractedDocument(document, opened, self._normalize)
