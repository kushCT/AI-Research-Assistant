"""Shared test fixtures: build small real PDFs on the fly, so tests need no files on disk."""

from pathlib import Path

import pytest
from fpdf import FPDF
from pypdf import PdfReader, PdfWriter


@pytest.fixture
def make_pdf(tmp_path):
    """make_pdf("name.pdf", ["page 1 text", "", "page 3 text"]) -> Path.

    An empty string makes a page with no text (like a scanned or blank page).
    """

    def _make(name: str, page_texts: list[str], folder: Path = tmp_path) -> Path:
        pdf = FPDF()
        pdf.set_font("Helvetica", size=12)
        for text in page_texts:
            pdf.add_page()
            if text:
                pdf.multi_cell(0, 8, text)
        path = folder / name
        pdf.output(str(path))
        return path

    return _make


@pytest.fixture
def encrypt_pdf():
    """encrypt_pdf(path, password, algorithm="RC4-128") -> Path of an encrypted copy.

    algorithm: "RC4-128", "AES-128" or "AES-256" (AES needs the `cryptography` package).
    """

    def _encrypt(path: Path, password: str, algorithm: str = "RC4-128") -> Path:
        writer = PdfWriter(clone_from=PdfReader(path))
        writer.encrypt(user_password=password, owner_password="owner", algorithm=algorithm)
        out = path.with_name(f"encrypted-{path.name}")
        with out.open("wb") as f:
            writer.write(f)
        return out

    return _encrypt
