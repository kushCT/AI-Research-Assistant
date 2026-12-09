"""Load the ingested corpus (documents.jsonl + pages.jsonl) and check the two files agree.

The two files are replaced one after the other, not as one transaction (LLD D-6), so a
crash between the replacements, a hand edit or a stale copy can leave them disagreeing.
Everything downstream (chunking, search, citations) trusts these records, so a
disagreement is an error here, with a clear message, rather than a wrong citation later.

Checks consistency between the files, not field types: only our own writer produces them.
"""

import json
from dataclasses import dataclass, fields
from pathlib import Path

from research_assistant.storage.corpus_writer import DOCUMENTS_FILE, PAGES_FILE
from research_assistant.common.models import Document, Page


class CorpusError(Exception):
    """The ingested files are missing, malformed or disagree with each other."""


@dataclass(frozen=True)
class Corpus:
    """Everything Feature 1 produced, in file order. Tuples, so it can't be changed by accident."""

    documents: tuple[Document, ...]
    pages: tuple[Page, ...]


def load_corpus(data_dir: Path) -> Corpus:
    """Read and check `<data_dir>/documents.jsonl` and `<data_dir>/pages.jsonl`.

    Raises CorpusError naming the problem (and the file and line, where there is one).
    """
    data_dir = Path(data_dir)
    documents = _read_records(data_dir / DOCUMENTS_FILE, Document)
    pages = _read_records(data_dir / PAGES_FILE, Page)
    _check_consistent(documents, pages)
    return Corpus(tuple(documents), tuple(pages))


def _read_records(path: Path, record_type: type) -> list:
    if not path.is_file():
        raise CorpusError(f"{path} not found. Run ingest first.")
    expected = {f.name for f in fields(record_type)}
    # Split on "\n" only. The writer stores text with ensure_ascii=False, so characters
    # like U+2028 appear raw inside JSON strings, and str.splitlines() would treat them
    # as line breaks and cut a record in half.
    lines = path.read_text(encoding="utf-8").split("\n")
    if lines[-1] == "":
        lines.pop()  # the newline that ends the last record
    records = []
    for number, line in enumerate(lines, start=1):
        try:
            data = json.loads(line)
        except json.JSONDecodeError as e:
            raise _error(f"{path.name} line {number}: not valid JSON ({e.msg}).") from e
        if not isinstance(data, dict) or set(data) != expected:
            raise _error(f"{path.name} line {number}: expected fields {sorted(expected)}.")
        records.append(record_type(**data))
    return records


def _check_consistent(documents: list[Document], pages: list[Page]) -> None:
    if not documents:
        raise _error(f"{DOCUMENTS_FILE} has no documents.")

    by_id: dict[str, Document] = {}
    for doc in documents:
        if doc.doc_id in by_id:
            raise _error(f"{DOCUMENTS_FILE}: {doc.file_name} ({doc.doc_id}) is listed twice.")
        by_id[doc.doc_id] = doc

    page_numbers: dict[str, list[int]] = {doc_id: [] for doc_id in by_id}
    for page in pages:
        doc = by_id.get(page.doc_id)
        if doc is None:
            raise _error(f"{PAGES_FILE}: page {page.page_number} of {page.file_name} "
                         f"belongs to no document in {DOCUMENTS_FILE}.")
        if page.file_name != doc.file_name:
            raise _error(f"{PAGES_FILE}: page {page.page_number} says file {page.file_name!r}, "
                         f"but its document in {DOCUMENTS_FILE} is {doc.file_name!r}.")
        page_numbers[page.doc_id].append(page.page_number)

    # One comparison catches missing, duplicate, out-of-order and extra pages.
    for doc_id, found in page_numbers.items():
        doc = by_id[doc_id]
        if found != list(range(1, doc.num_pages + 1)):
            shown = found if len(found) <= 10 else found[:10] + ["..."]
            raise _error(f"{doc.file_name}: expected pages 1..{doc.num_pages} in order, "
                         f"found {shown}.")


def _error(problem: str) -> CorpusError:
    return CorpusError(f"{problem} Re-run ingest to rebuild the output.")
