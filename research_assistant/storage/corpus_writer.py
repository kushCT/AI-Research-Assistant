"""Where ingested documents and pages are saved.

The pipeline only knows the CorpusSink interface: "give me a writer for this document;
if the block finishes, keep it; if it raises, drop it" (a unit of work). JSONL is today's
implementation; another store (e.g. SQLite) would be a second class with the same shape.
"""

import json
import os
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Protocol

from research_assistant.common.models import Document, Page

# File names inside the output folder. Shared with corpus.py, which reads them back.
DOCUMENTS_FILE = "documents.jsonl"
PAGES_FILE = "pages.jsonl"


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

    Committed records are collected in memory. Both files are published when the run
    ends, only if it ended without an exception and at least one document was committed;
    otherwise the previous output is left untouched.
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
        return self._out_dir / DOCUMENTS_FILE

    @property
    def pages_path(self) -> Path:
        return self._out_dir / PAGES_FILE

    def __enter__(self) -> "JsonlCorpusWriter":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is None and self._documents:
            self._publish()

    def _publish(self) -> None:
        """Replace both output files without ever leaving a half-written one behind.

        Both files are first written in full to hidden temp files; only then is each
        renamed over the real file. os.replace is atomic for ONE file: a reader sees the
        old file or the new one, never a mix. The temp files sit in the output folder
        because a rename is only atomic within one filesystem.

        Known limitation (LLD D-6): the two renames are separate steps, not one
        transaction. If the second one fails, or the process dies between them,
        pages.jsonl is new while documents.jsonl is old, and that can't be rolled back.
        Re-running ingest fixes it.
        """
        self._out_dir.mkdir(parents=True, exist_ok=True)
        temp_documents = _temp_path(self.documents_path)
        temp_pages = _temp_path(self.pages_path)
        try:
            _write_jsonl(self._documents, temp_documents)
            _write_jsonl(self._pages, temp_pages)
            os.replace(temp_pages, self.pages_path)
            os.replace(temp_documents, self.documents_path)
        finally:
            # Runs on success, error and Ctrl-C. After a success both temp files were
            # renamed away, so there is nothing to delete.
            temp_documents.unlink(missing_ok=True)
            temp_pages.unlink(missing_ok=True)

    @contextmanager
    def document(self, doc: Document) -> Iterator[PageWriter]:
        pending = _PendingPages()
        yield pending
        # Only reached if the block didn't raise: commit. If it raised, nothing is kept.
        self._documents.append(doc)
        self._pages.extend(pending.pages)


def _temp_path(path: Path) -> Path:
    """Hidden file next to `path`, e.g. data/.pages.jsonl.tmp. A fixed name, so a temp
    file left by a killed run is simply overwritten by the next one."""
    return path.with_name(f".{path.name}.tmp")


def _write_jsonl(records: list, path: Path) -> None:
    """One JSON object per line. Keys sorted so identical data gives identical bytes."""
    with path.open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(asdict(record), ensure_ascii=False, sort_keys=True) + "\n")
