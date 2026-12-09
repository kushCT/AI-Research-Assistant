"""Extraction of real PDFs through PageExtractor + PypdfBackend.

Moved from test_pdf_extractor.py: same cases, now calling the new classes via
support.extract() instead of the removed extract_pdf().
"""

import pytest
from pypdf import PageObject, PdfReader, PdfWriter
from support import corrupt_pdf, extract

from research_assistant.ingestion.errors import FailureReason, PdfExtractionError
from research_assistant.ingestion.extractor import PageExtractor
from research_assistant.ingestion.pypdf_backend import PypdfBackend
from research_assistant.ingestion.source_files import SourceFile, file_sha256


def test_extracts_one_page_per_physical_page_with_numbers(make_pdf):
    path = make_pdf("guide.pdf", ["Cleaning is twice a year.", "Inspect the inverter monthly."])
    document, pages = extract(path)

    assert document.file_name == "guide.pdf"
    assert document.num_pages == 2
    assert [p.page_number for p in pages] == [1, 2]
    assert [p.page_label for p in pages] == ["1", "2"]   # no labels defined -> physical numbers
    assert "twice a year" in pages[0].text
    assert "inverter monthly" in pages[1].text
    assert all(p.doc_id == document.doc_id for p in pages)


def test_empty_page_is_kept_with_empty_text(make_pdf):
    path = make_pdf("scan.pdf", ["Intro text.", "", "Conclusion text."])
    _, pages = extract(path)

    assert [p.page_number for p in pages] == [1, 2, 3]   # numbering has no gap
    assert pages[1].text == ""
    assert "Conclusion" in pages[2].text


def test_doc_id_is_content_hash_not_file_name(make_pdf, tmp_path):
    original = make_pdf("a.pdf", ["Same content."])
    renamed = tmp_path / "renamed.pdf"
    renamed.write_bytes(original.read_bytes())
    different = make_pdf("b.pdf", ["Different content."])

    assert extract(original)[0].doc_id == extract(renamed)[0].doc_id
    assert extract(original)[0].doc_id != extract(different)[0].doc_id
    assert extract(original)[0].doc_id == file_sha256(original)


def test_extraction_is_deterministic(make_pdf):
    path = make_pdf("guide.pdf", ["Page one.", "Page two."])
    assert extract(path) == extract(path)


def test_printed_page_labels_are_read(make_pdf, tmp_path):
    # A document whose first two pages are front matter numbered i, ii,
    # then the body starts again at 1.
    plain = make_pdf("plain.pdf", ["Preface", "Contents", "Chapter one", "Chapter two"])
    writer = PdfWriter(clone_from=PdfReader(plain))
    writer.set_page_label(0, 1, style="/r")             # pages 1-2 -> i, ii
    writer.set_page_label(2, 3, style="/D", start=1)    # pages 3-4 -> 1, 2
    labelled = tmp_path / "labelled.pdf"
    with labelled.open("wb") as f:
        writer.write(f)

    _, pages = extract(labelled)
    assert [(p.page_number, p.page_label) for p in pages] == [(1, "i"), (2, "ii"), (3, "1"), (4, "2")]


def test_page_that_fails_to_extract_is_kept_with_its_error(make_pdf, monkeypatch):
    # Review finding 2: exercises the REAL backend's per-page except branch, which the
    # fake-backend pipeline tests never reach. Page 2's extraction raises; pages 1 and 3 don't.
    path = make_pdf("report.pdf", ["Page one.", "Page two.", "Page three."])
    real_extract_text = PageObject.extract_text
    calls = []

    def flaky_extract_text(self, *args, **kwargs):
        calls.append(1)
        if len(calls) == 2:
            raise KeyError("malformed font")
        return real_extract_text(self, *args, **kwargs)

    monkeypatch.setattr(PageObject, "extract_text", flaky_extract_text)

    with PageExtractor(PypdfBackend()).open(SourceFile.from_path(path)) as extracted:
        items = list(extracted.pages())

    assert [item.page.page_number for item in items] == [1, 2, 3]   # the document isn't lost
    assert items[1].page.text == ""
    assert items[1].error == "KeyError: 'malformed font'"
    assert items[0].error is None and "Page one" in items[0].page.text
    assert items[2].error is None and "Page three" in items[2].page.text


def test_not_a_pdf_raises_clear_error(tmp_path):
    fake = tmp_path / "notes.pdf"
    fake.write_text("this is not a pdf")
    with pytest.raises(PdfExtractionError, match="notes.pdf") as info:
        extract(fake)
    assert info.value.reason is FailureReason.NOT_A_PDF


def test_truncated_pdf_raises_clear_error(make_pdf, tmp_path):
    good = make_pdf("good.pdf", ["Some text."])
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(good.read_bytes()[:200])   # cut off mid-file
    with pytest.raises(PdfExtractionError):
        extract(broken)


def test_broken_page_list_raises_not_a_pdf(make_pdf):
    # Bug 6: the page list is loaded lazily, so its error used to escape the translation
    # boundary as a raw pypdf PdfReadError and crash the whole run.
    broken = corrupt_pdf(make_pdf("broken.pdf", ["Text."]), b"/Kids [", b"/Kids 99 0 R [")
    with pytest.raises(PdfExtractionError, match="broken.pdf") as info:
        extract(broken)
    assert info.value.reason is FailureReason.NOT_A_PDF
    assert "Kids" in info.value.detail      # pypdf's own message is kept for debugging


def test_pdf_with_no_pages_raises_no_pages(make_pdf):
    # LLD D-3: the page-tree node is no longer recognised, so pypdf finds 0 pages.
    # Before, this was "ingested" as a 0-page document with no warning.
    empty = corrupt_pdf(make_pdf("empty.pdf", ["Text."]), b"/Type /Pages", b"/Type /Pagez")
    with pytest.raises(PdfExtractionError, match="empty.pdf") as info:
        extract(empty)
    assert info.value.reason is FailureReason.NO_PAGES


def test_password_protected_pdf_raises(make_pdf, encrypt_pdf):
    locked = encrypt_pdf(make_pdf("secret.pdf", ["Hidden."]), password="hunter2")
    with pytest.raises(PdfExtractionError, match="password") as info:
        extract(locked)
    assert info.value.reason is FailureReason.PASSWORD


def test_empty_password_encryption_still_opens(make_pdf, encrypt_pdf):
    # Common in the wild: encrypted only to restrict printing, empty open-password.
    restricted = encrypt_pdf(make_pdf("restricted.pdf", ["Readable."]), password="")
    _, pages = extract(restricted)
    assert "Readable" in pages[0].text


@pytest.mark.parametrize("algorithm", ["AES-128", "AES-256"])
def test_aes_with_empty_password_opens_and_extracts_text(make_pdf, encrypt_pdf, algorithm):
    # LLD D-5: restricting printing/editing in modern PDF tools usually means AES with an
    # empty open password. Without `cryptography`, AES-256 crashed the run and AES-128
    # was stored as empty pages ("scanned images need OCR").
    restricted = encrypt_pdf(make_pdf("restricted.pdf", ["Readable."]), password="", algorithm=algorithm)
    _, pages = extract(restricted)
    assert "Readable" in pages[0].text


def test_aes_with_real_password_raises_password(make_pdf, encrypt_pdf):
    locked = encrypt_pdf(make_pdf("secret.pdf", ["Hidden."]), password="hunter2", algorithm="AES-256")
    with pytest.raises(PdfExtractionError) as info:
        extract(locked)
    assert info.value.reason is FailureReason.PASSWORD
