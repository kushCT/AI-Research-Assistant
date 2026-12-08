"""Where ingested documents and pages are saved.

The pipeline only knows the CorpusSink interface: "give me a writer for this document;
if the block finishes, keep it; if it raises, drop it" (a unit of work). JSONL is today's
implementation; another store (e.g. SQLite) would be a second class with the same shape.
"""

import json
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Protocol

from research_assistant.models import Document, Page


class PageWriter(Protocol):
    def add(self, page: Page) -> None: ...


class CorpusSink(Protocol):
    def document(self, doc: Document) -> AbstractContextManager[PageWriter]:
        """Commit `doc` and its pages when the block exits normally; drop them if it raises."""
        ...


class _PendingPages:
    """Pages of the document currently being written, kept until it commits."""

    def __init__(self) -> None:
        self.pages: list[Page] = []

    def add(self, page: Page) -> None:
        self.pages.append(page)


class JsonlCorpusWriter:
    """Writes documents.jsonl and pages.jsonl. Use as a context manager around the run.

    Phase 1 keeps the pre-restructure behaviour: committed records are collected in memory
    and both files are written when the run ends, only if at least one document was
    committed. Phase 2 replaces this with streaming temp files and an atomic swap.
    """

    def __init__(self, out_dir: Path) -> None:
        self._out_dir = Path(out_dir)
        self._documents: list[Document] = []
        self._pages: list[Page] = []

    @property
    def committed_documents(self) -> int:
        return len(self._documents)

    @property
    def documents_path(self) -> Path:
        return self._out_dir / "documents.jsonl"

    @property
    def pages_path(self) -> Path:
        return self._out_dir / "pages.jsonl"

    def __enter__(self) -> "JsonlCorpusWriter":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is None and self._documents:
            _write_jsonl(self._documents, self.documents_path)
            _write_jsonl(self._pages, self.pages_path)

    @contextmanager
    def document(self, doc: Document) -> Iterator[PageWriter]:
        pending = _PendingPages()
        yield pending
        # Only reached if the block didn't raise: commit. If it raised, nothing is kept.
        self._documents.append(doc)
        self._pages.extend(pending.pages)


def _write_jsonl(records: list, path: Path) -> None:
    """One JSON object per line. Keys sorted so identical data gives identical bytes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(asdict(record), ensure_ascii=False, sort_keys=True) + "\n")
