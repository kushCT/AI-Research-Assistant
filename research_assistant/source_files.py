"""Which files to ingest, and what their content identity is."""

import hashlib
from dataclasses import dataclass
from pathlib import Path


def find_pdfs(folder: Path) -> list[Path]:
    """PDF files directly in `folder` (not subfolders), sorted by name so order is deterministic.

    The extension is matched in any case (.pdf, .PDF, .Pdf). glob("*.pdf") is case-sensitive
    on macOS and Linux, and glob's case_sensitive=False needs Python 3.12; we support 3.11.
    """
    return sorted(
        (p for p in Path(folder).iterdir() if p.suffix.lower() == ".pdf"),
        key=lambda p: p.name,
    )


def file_sha256(path: Path) -> str:
    """Hash the file's bytes. Reads in blocks so large PDFs don't load into memory at once."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


@dataclass(frozen=True)
class SourceFile:
    """A file plus its content identity (doc_id = SHA-256 of its bytes).

    Create it only with SourceFile.from_path(path), never by calling the class directly:
    that way a doc_id always comes from hashing the bytes and can't be passed in wrongly.
    Python can't make a constructor private, so this is a convention checked by a test.
    """

    path: Path
    doc_id: str

    @property
    def file_name(self) -> str:
        return self.path.name

    @classmethod
    def from_path(cls, path: Path) -> "SourceFile":
        """Hash the file and return its SourceFile. Raises OSError if it can't be read."""
        path = Path(path)
        return cls(path=path, doc_id=file_sha256(path))
