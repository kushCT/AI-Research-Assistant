"""PdfBackend implemented with pypdf.

This is the ONLY module that imports pypdf (adapter pattern). It presents our PdfBackend
interface and translates pypdf's exceptions into PdfExtractionError, so pypdf's types
never leak into the rest of the code. Replacing pypdf means writing another backend.

Known gaps:
- PdfReader(path) reads the whole file into memory (file-handle reading is deferred).
- AES needs the `cryptography` package, which isn't a dependency yet (Phase 3c).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError

from research_assistant.ingestion.errors import FailureReason, PdfExtractionError
from research_assistant.ingestion.extractor import RawPage


class PypdfBackend:
    """Opens PDFs with pypdf. Conforms to extractor.PdfBackend."""

    @contextmanager
    def open(self, path: Path) -> Iterator["_PypdfDocument"]:
        reader = self._open_reader(path)
        num_pages = self._count_pages(reader, path)
        yield _PypdfDocument(reader, num_pages, self._read_labels(reader))

    @staticmethod
    def _open_reader(path: Path) -> PdfReader:
        try:
            reader = PdfReader(path)
        except (PdfReadError, ValueError, OSError) as e:
            raise PdfExtractionError(FailureReason.NOT_A_PDF, path.name, str(e)) from e

        if reader.is_encrypted:
            # Many PDFs are "encrypted" with an empty password just to restrict
            # printing/copying; those still open. A real password we can't supply.
            try:
                reader.decrypt("")
                _ = len(reader.pages)  # forces a read; raises if decryption didn't work
            except (FileNotDecryptedError, PdfReadError, NotImplementedError) as e:
                raise PdfExtractionError(FailureReason.PASSWORD, path.name) from e
        return reader

    @staticmethod
    def _count_pages(reader: PdfReader, path: Path) -> int:
        """Load the page list inside the translation boundary and check it isn't empty.

        pypdf loads the page list lazily, on the first `reader.pages` access. Before, that
        happened later, outside any try, so a broken page list escaped as a raw pypdf
        error and crashed the whole run (bug 6).
        """
        try:
            num_pages = len(reader.pages)
        except (PdfReadError, ValueError) as e:  # same types and diagnosis as opening
            raise PdfExtractionError(FailureReason.NOT_A_PDF, path.name, str(e)) from e
        if num_pages == 0:  # nothing to ingest; accepting it would hide a broken file (LLD D-3)
            raise PdfExtractionError(FailureReason.NO_PAGES, path.name)
        return num_pages

    @staticmethod
    def _read_labels(reader: PdfReader) -> list[str]:
        try:
            return list(reader.page_labels)
        except Exception:  # malformed label tables exist in the wild; fall back to 1, 2, 3...
            return []


class _PypdfDocument:
    """An opened pypdf document. Conforms to extractor.OpenPdf."""

    def __init__(self, reader: PdfReader, num_pages: int, labels: list[str]) -> None:
        self._reader = reader
        self._labels = labels
        self.num_pages = num_pages   # counted (and validated) by PypdfBackend._count_pages

    def iter_pages(self) -> Iterator[RawPage]:
        for index, pdf_page in enumerate(self._reader.pages):
            number = index + 1
            label = self._labels[index] if index < len(self._labels) else str(number)
            try:
                text, error = pdf_page.extract_text() or "", None
            except Exception as e:  # pypdf can fail on individual malformed pages
                text, error = "", f"{type(e).__name__}: {e}"
            yield RawPage(page_number=number, label=label, text=text, error=error)
