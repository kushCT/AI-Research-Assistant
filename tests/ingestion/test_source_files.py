import re
from pathlib import Path

from research_assistant.ingestion.source_files import SourceFile, file_sha256, find_pdfs

PACKAGE = Path(__file__).resolve().parents[2] / "research_assistant"


def test_source_file_id_is_hash_of_bytes(tmp_path):
    path = tmp_path / "a.pdf"
    path.write_bytes(b"some bytes")

    source = SourceFile.from_path(path)

    assert source.doc_id == file_sha256(path)
    assert source.file_name == "a.pdf"


def test_find_pdfs_sorted_top_level_only(tmp_path):
    for name in ["b.pdf", "a.pdf", "notes.txt"]:
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.pdf").write_bytes(b"x")

    assert [p.name for p in find_pdfs(tmp_path)] == ["a.pdf", "b.pdf"]


def test_find_pdfs_accepts_any_case_of_the_extension(tmp_path):
    # Bug 1: scanners and Windows tools often write REPORT.PDF; it used to be skipped silently.
    for name in ["b.pdf", "A.PDF", "c.Pdf", "notes.txt", "pdf", "x.pdf.txt", "y.pdfx"]:
        (tmp_path / name).write_bytes(b"x")

    # Order is still by exact name (code points), so uppercase sorts before lowercase.
    assert [p.name for p in find_pdfs(tmp_path)] == ["A.PDF", "b.pdf", "c.Pdf"]


def test_source_file_is_only_constructed_via_from_path():
    # D-2: a doc_id must always come from hashing the bytes. Python can't make the
    # constructor private, so check that no package code calls SourceFile(...) directly.
    direct_calls = [
        f"{path.name}:{number}: {line.strip()}"
        for path in PACKAGE.rglob("*.py")
        for number, line in enumerate(path.read_text().splitlines(), start=1)
        if re.search(r"\bSourceFile\(", line)
    ]
    assert direct_calls == []
