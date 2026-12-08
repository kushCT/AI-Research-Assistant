"""PdfBackend implemented with pypdf.

This is the ONLY module that imports pypdf (adapter pattern). It presents our PdfBackend
interface and translates pypdf's exceptions into PdfExtractionError, so pypdf's types
never leak into the rest of the code. Replacing pypdf means writing another backend.

Phase 1 keeps the pre-restructure behaviour exactly. Known gaps, fixed in later phases:
- PdfReader(path) reads the whole file into memory (Phase 2: open by file handle).
- The page tree is loaded outside the translation boundary, so a broken page tree
  still raises an untranslated pypdf error (bug 6, Phase 3).
- AES needs the `cryptography` package, which isn't a dependency yet (Phase 3).
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import FileNotDecryptedError, PdfReadError

from research_assistant.errors import FailureReason, PdfExtractionError
from research_assistant.extractor import RawPage


class PypdfBackend:
    """Opens PDFs with pypdf. Conforms to extractor.PdfBackend."""

    @contextmanager
    def open(self, path: Path) -> Iterator["_PypdfDocument"]:
        reader = self._open_reader(path)
        yield _PypdfDocument(reader, self._read_labels(reader))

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
    def _read_labels(reader: PdfReader) -> list[str]:
        try:
            return list(reader.page_labels)
        except Exception:  # malformed label tables exist in the wild; fall back to 1, 2, 3...
            return []


class _PypdfDocument:
    """An opened pypdf document. Conforms to extractor.OpenPdf."""

    def __init__(self, reader: PdfReader, labels: list[str]) -> None:
        self._reader = reader
        self._labels = labels
        self.num_pages = len(reader.pages)

    def iter_pages(self) -> Iterator[RawPage]:
        for index, pdf_page in enumerate(self._reader.pages):
            number = index + 1
            label = self._labels[index] if index < len(self._labels) else str(number)
            try:
                text, error = pdf_page.extract_text() or "", None
            except Exception as e:  # pypdf can fail on individual malformed pages
                text, error = "", f"{type(e).__name__}: {e}"
            yield RawPage(page_number=number, label=label, text=text, error=error)
