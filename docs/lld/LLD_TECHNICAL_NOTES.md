# LLD technical notes: Feature 1, PDF → pages

Implementation detail for [feature-1-pdf-to-pages.md](feature-1-pdf-to-pages.md): signatures,
contracts, the exception mapping, algorithms, edge cases and test cases. The design reasoning
lives in the main LLD and is not repeated here. If the two disagree, the main LLD wins.

Every item is marked **[P1]** (implemented in Phase 1, approved), **[P2]** or **[P3]**
(approved, not implemented). Decision IDs refer to the main LLD's §11.

---

## 1. Signatures

### `errors.py` [P1]
```python
class FailureReason(Enum):
    UNREADABLE_FILE = "cannot read file"
    NOT_A_PDF = "not a readable PDF"
    PASSWORD = "encrypted with a password"
    # [P3] UNSUPPORTED = "uses an unsupported PDF feature"
    # [P3] MISSING_DEPENDENCY = "needs a library that isn't installed"
    # [P3] NO_PAGES = "no pages found"                       (LLD D-3)

def describe_failure(file_name: str, reason: FailureReason, detail: str = "") -> str
    # "<file_name>: <reason.value>" + (" (<detail>)" if detail else "")
    # shared by PdfExtractionError and the Failed outcome so both print the same text

class PdfExtractionError(Exception):
    def __init__(self, reason: FailureReason, file_name: str, detail: str = "") -> None
    reason: FailureReason
    file_name: str
    detail: str
```

### `source_files.py` [P1]
```python
def find_pdfs(folder: Path) -> list[Path]   # top level, glob("*.pdf"), sorted by name
                                            # [P3] suffix.lower() == ".pdf"
def file_sha256(path: Path) -> str          # 64 KiB blocks; raises OSError

@dataclass(frozen=True)
class SourceFile:                            # LLD D-2
    path: Path
    doc_id: str
    @property
    def file_name(self) -> str               # path.name
    @classmethod
    def from_path(cls, path: Path) -> "SourceFile"   # hashes; raises OSError
```

### `extractor.py` [P1]
```python
@dataclass(frozen=True)
class RawPage:
    page_number: int
    label: str
    text: str
    error: str | None = None

class OpenPdf(Protocol):
    num_pages: int
    def iter_pages(self) -> Iterator[RawPage]: ...

class PdfBackend(Protocol):
    def open(self, path: Path) -> AbstractContextManager[OpenPdf]: ...

@dataclass(frozen=True)
class ExtractedPage:
    page: Page
    error: str | None

class ExtractedDocument:
    def __init__(self, document: Document, opened: OpenPdf, normalize: Callable[[str], str]) -> None
    document: Document
    def pages(self) -> Iterator[ExtractedPage]

class PageExtractor:
    def __init__(self, backend: PdfBackend, normalize: Callable[[str], str] = normalize_text) -> None
    @contextmanager
    def open(self, source: SourceFile) -> Iterator[ExtractedDocument]
```

### `pypdf_backend.py` [P1]
```python
class PypdfBackend:                          # conforms to PdfBackend
    @contextmanager
    def open(self, path: Path) -> Iterator[_PypdfDocument]

class _PypdfDocument:                        # conforms to OpenPdf
    num_pages: int
    def iter_pages(self) -> Iterator[RawPage]
```

### `corpus_writer.py`
```python
class PageWriter(Protocol):                  # [P1]
    def add(self, page: Page) -> None: ...

class CorpusSink(Protocol):                  # [P1]
    def document(self, doc: Document) -> AbstractContextManager[PageWriter]: ...

class JsonlCorpusWriter:                     # [P1] conforms to CorpusSink; context manager
    def __init__(self, out_dir: Path) -> None
    committed_documents: int                 # property
    documents_path: Path                     # property
    pages_path: Path                         # property
```

### `ingest.py` [P1]
```python
@dataclass(frozen=True)
class Ingested:
    document: Document
    empty_pages: tuple[int, ...]             # text == "" and error is None
    failed_pages: tuple[int, ...]            # error is not None

@dataclass(frozen=True)
class Duplicate:
    file_name: str
    kept_file_name: str

@dataclass(frozen=True)
class Failed:
    file_name: str
    reason: FailureReason
    detail: str
    message: str                             # property, via describe_failure

FileOutcome = Ingested | Duplicate | Failed

class IngestPipeline:
    def __init__(self, extractor: PageExtractor, sink: CorpusSink) -> None
    def run(self, paths: Iterable[Path]) -> Iterator[FileOutcome]

class IngestSummary:
    ingested: list[Ingested]; duplicates: list[Duplicate]; failures: list[Failed]
    def record(self, outcome: FileOutcome) -> None
    total_pages: int                         # property

def format_report(summary: IngestSummary) -> str
def main(argv: list[str] | None = None) -> int
```

## 2. Contracts

**`PdfBackend.open(path)`**
- Raises only `PdfExtractionError` for problems with the file. [P1 gap: a broken page tree or
  `DependencyError` still escapes untranslated; fixed in P3.]
- Inside the `with` block the file is open and decrypted if needed. [P3] The page tree is loaded
  inside the translation boundary and `num_pages ≥ 1` (LLD D-3).
- Pages must be consumed inside the `with` block. [P2] The file handle is closed when it exits.
- `iter_pages()` yields exactly `num_pages` items in physical order. It never raises for a single
  bad page (it yields `RawPage(text="", error=...)`). [P3] Exception: `MISSING_DEPENDENCY` raises.

**`PageExtractor.open(source)`**: builds `Document(source.doc_id, source.file_name,
opened.num_pages)`; maps each `RawPage` to `ExtractedPage(Page(..., text=normalize(raw.text)),
raw.error)`; holds no state between documents.

**`CorpusSink.document(doc)`**: commits the document and its pages on normal exit; on exception
nothing of the document remains and the exception propagates. Documents commit in the order their
blocks complete.

**`IngestPipeline.run(paths)`**: a generator; nothing happens until iterated. Exactly one outcome per
path, in order. Never raises for a per-file problem. Any other exception propagates. No file is open
while the generator is suspended (`_ingest_one` finishes each file before the `yield`); P2 must keep
this.

**`SourceFile`**: `doc_id == file_sha256(path)` at construction. Only `from_path` constructs it; a
test scans the package for direct calls.

**`main`**: exit 0 written, 1 nothing readable (existing output kept, LLD D-4), 2 folder missing.
[P2] 3 for any `Exception` escaping the run (LLD D-8): print a one-line error and the traceback to
stderr. `KeyboardInterrupt` is not caught, so Ctrl-C keeps Python's default exit status.

## 3. Error mapping

### 3.1 [P1] Current translation in `PypdfBackend`
- `PdfReader(path)` raising `PdfReadError`, `ValueError` or `OSError` → `NOT_A_PDF` (detail = message).
  Note: `OSError` includes `FileNotFoundError`, so a file deleted after hashing is misreported as
  `NOT_A_PDF`.
- Encrypted: `decrypt("")` then `len(reader.pages)`; `FileNotDecryptedError`, `PdfReadError` or
  `NotImplementedError` → `PASSWORD`.
- Page labels: any exception → labels `1..n`.
- One page's `extract_text()`: any exception → `RawPage(text="", error="<Type>: <message>")`.
- Not translated: `DependencyError` anywhere; `PdfReadError` from a broken page tree in
  `_PypdfDocument.__init__` (`len(reader.pages)` for unencrypted files).

### 3.2 [P3] Target: ordered translation table
First match wins. Verified in pypdf 7.3.0: `FileNotDecryptedError` subclasses `PdfReadError`;
`DependencyError` subclasses only `Exception`.

| Order | Library exception | Reason |
|---|---|---|
| 1 | `FileNotDecryptedError` | `PASSWORD` |
| 2 | `DependencyError` | `MISSING_DEPENDENCY` |
| 3 | `NotImplementedError` | `UNSUPPORTED` |
| 4 | `PdfReadError`, `ValueError` | `NOT_A_PDF` |
| 5 | `OSError` | `UNREADABLE_FILE` |

`PdfExtractionError` raised inside the boundary passes through. Originals are chained with
`raise ... from e`. A test asserts no entry is shadowed by an earlier, more general one. The table
applies to opening, loading the page tree, and `DependencyError` from any page; other per-page
exceptions still become `RawPage(error=...)`.

`decrypt("")` returns `PasswordType.NOT_DECRYPTED` on a wrong password instead of raising; P3 checks
the return value explicitly and raises `PASSWORD`.

## 4. Memory per stage

| Stage | [P1] today | [P2] target |
|---|---|---|
| Opening a PDF | whole file (`PdfReader(path)` does `BytesIO(fh.read())`) | file handle; pypdf seeks |
| Page iteration | one page at a time | same |
| Pending pages | every committed page of every document until the run ends | written immediately |
| pypdf object cache | parsed objects of the current document | same; released when it closes |
| Summary | outcomes: page *numbers* of empty/failed pages, no text | same |
| Hashing | one 64 KiB block | same |

## 5. Algorithms

### 5.1 [P1] `IngestPipeline.run` and `_ingest_one`
```python
def run(self, paths):
    kept: dict[str, str] = {}          # doc_id -> kept file name; belongs to THIS run only
    for path in paths:
        yield self._ingest_one(Path(path), kept)

# _ingest_one(path, kept):
try:
    source = SourceFile.from_path(path)
except OSError as e:
    return Failed(path.name, FailureReason.UNREADABLE_FILE, str(e))
if source.doc_id in kept:
    return Duplicate(source.file_name, kept[source.doc_id])
try:
    with self._extractor.open(source) as extracted, \
         self._sink.document(extracted.document) as writer:
        for item in extracted.pages():
            writer.add(item.page)
            # error is not None -> failed_pages; text == "" -> empty_pages
except PdfExtractionError as e:                 # the sink has already dropped this document
    return Failed(source.file_name, e.reason, e.detail)
kept[source.doc_id] = source.file_name          # only after a successful commit
return Ingested(extracted.document, empty_pages, failed_pages)
```
`kept` is local to `run()` so a pipeline object can run more than once without reporting files as
duplicates of themselves (code review, 2026-12-09). Incremental ingest would pass the already-ingested
`doc_id`s into `run()` explicitly rather than keep them on the object.

### 5.2 [P3] `PypdfBackend.open`
```python
@contextmanager
def open(self, path):
    with path.open("rb") as handle, self._translated(path):     # [P2] handle, not path
        reader = PdfReader(handle)
        if reader.is_encrypted and reader.decrypt("") == PasswordType.NOT_DECRYPTED:
            raise PdfExtractionError(FailureReason.PASSWORD, path.name)
        num_pages = len(reader.pages)          # page tree loaded inside the boundary
        if num_pages == 0:
            raise PdfExtractionError(FailureReason.NO_PAGES, path.name)      # LLD D-3
        labels = self._read_labels(reader)     # falls back to 1..n
        yield _PypdfDocument(reader, num_pages, labels, path, self._translated)
```
`_translated(path)` is a context manager applying §3.2.

### 5.3 [P1] `JsonlCorpusWriter` today
`document(doc)` yields a list-backed writer; after the block exits normally it appends the document
and its pages to in-memory lists. `__exit__` writes both files (`json.dumps(asdict(r),
ensure_ascii=False, sort_keys=True)` per line, UTF-8) only if there was no exception and
`committed_documents > 0`; it creates the output folder only then.

### 5.4 [P2] `JsonlCorpusWriter` target
| Step | Action |
|---|---|
| enter | Create the output folder if needed; it stays even if nothing is published (LLD D-11). Open `<out>/.ingest.lock` and take `fcntl.flock(fd, LOCK_EX \| LOCK_NB)`; `BlockingIOError` → abort the run with "another ingest is running", exit 3 (LLD D-7, D-12). Open `<out>/.documents.jsonl.tmp` and `<out>/.pages.jsonl.tmp` in binary write mode, overwriting leftovers. |
| `document(doc)` enter | `offset = pages_tmp.tell()` |
| `add(page)` | write the JSON line, UTF-8 encoded |
| `document` normal exit | write the document line; `committed_documents += 1` |
| `document` exit by exception | `pages_tmp.truncate(offset)`; `pages_tmp.seek(offset)`; re-raise |
| exit, success, ≥ 1 document | `flush` + `os.fsync` both temp files; `os.replace` pages, then documents (LLD D-6); open the folder with `os.open(out, O_RDONLY)` and `os.fsync` it (LLD D-9) |
| exit, otherwise | close and delete both temp files; existing output untouched (LLD D-4) |
| always | release the lock (closing the descriptor releases it; the lock file stays) |

On macOS `os.fsync` asks the OS to write its caches but doesn't force the drive's own cache
(`F_FULLFSYNC` would). Accepted as sufficient for this tool.

### 5.5 Determinism
Sorted file order, content-hash ids, pure normalization, sorted keys, single-threaded commit order.
Output also depends on the pypdf version and Python's Unicode data version (NFKC); the Feature 9
cache must include an extractor version in its keys.

## 6. Class diagram

```mermaid
classDiagram
    class IngestPipeline { +run(paths) Iterator~FileOutcome~ }
    class PageExtractor { +open(source) ExtractedDocument }
    class PdfBackend { <<Protocol>> +open(path) OpenPdf }
    class OpenPdf { <<Protocol>> +num_pages +iter_pages() Iterator~RawPage~ }
    class PypdfBackend
    class CorpusSink { <<Protocol>> +document(doc) PageWriter }
    class JsonlCorpusWriter { +committed_documents }
    class SourceFile { +path +doc_id +from_path(path)$ }
    class IngestSummary { +record(outcome) }
    class PdfExtractionError { +reason +detail }
    PdfBackend <|.. PypdfBackend
    CorpusSink <|.. JsonlCorpusWriter
    IngestPipeline --> PageExtractor
    IngestPipeline --> CorpusSink
    IngestPipeline ..> SourceFile
    PageExtractor --> PdfBackend
    PypdfBackend ..> PdfExtractionError : raises
    IngestSummary ..> IngestPipeline : consumes outcomes
```

## 7. Edge cases

"P1" is the code today. † = verified by experiment on 2026-12-09 (the AES targets with
`cryptography` installed); ‡ = from reading the code.

| Input | P1 (today) | Target |
|---|---|---|
| Normal text PDF † | OK | OK |
| Image-only page † | `""`, listed as no text | same |
| Byte-identical copy † | `Duplicate`, never opened | same |
| Not a PDF / empty / truncated † | `NOT_A_PDF` | same |
| RC4, empty password † | opens | same |
| RC4, real password † | `PASSWORD` | same |
| AES-128, empty password † | every page `""`, listed as no text | [P3] opens, text extracted |
| AES-256, empty password † | run crashes (`DependencyError`) | [P3] opens, text extracted |
| AES-256, real password † | run crashes | [P3] `PASSWORD` |
| Broken page tree † | run crashes (`PdfReadError`) | [P3] `NOT_A_PDF` |
| Page list points at missing objects † | ingested with 0 pages | [P3] `NO_PAGES` |
| No read permission † | `UNREADABLE_FILE` | same |
| File deleted after hashing, before opening ‡ | `NOT_A_PDF` (wrong reason) | [P3] `UNREADABLE_FILE` |
| File edited between hashing and parsing ‡ | `doc_id` of the old bytes | same (LLD D-10) |
| One page raises during extraction ‡ | `""`, counted in `failed_pages`, listed as no text | [P3] listed as failed to extract |
| `cryptography` missing, AES file | crash or empty pages | [P3] `MISSING_DEPENDENCY` |
| Malformed page-label table ‡ | labels `1..n` | same |
| `REPORT.PDF` ‡ | ignored | [P3] ingested |
| Disk full while writing ‡ | files are written directly at the end, so `pages.jsonl` can be left truncated (bug 3); traceback, exit 1 | [P2] temps deleted, old output intact, exit 3 |
| Ctrl-C or kill during extraction ‡ | nothing written (writing happens at the end) | [P2] temps deleted (Ctrl-C) or left and overwritten next run (kill); old output intact |
| Ctrl-C or kill during the final write ‡ | partial output files (bug 3) | [P2] old output intact |
| Two runs, same `--out` ‡ | last writer wins; files can interleave | [P2] second run refused, exit 3 (LLD D-7, D-12) |
| Empty input folder ‡ | exit 1; output folder not created | [P2] exit 1; output folder exists with only `.ingest.lock`, no JSONL files (LLD D-11) |

## 8. Test cases

**[P1] Implemented: 40 tests.**
- `test_golden.py`: `pdfs/` output and report byte-identical to `tests/golden/` (captured before
  the restructure).
- `test_text_normalization.py` (4): ligatures, whitespace, NUL, idempotence.
- `test_extraction.py` (10): one page per physical page; empty page kept; `doc_id` is the content
  hash; deterministic; page labels; a page whose extraction raises is kept as `""` with its error
  (real backend); not a PDF (`NOT_A_PDF`); truncated; password (`PASSWORD`); empty-password RC4
  opens.
- `test_source_files.py` (3): `SourceFile` id is the hash; `find_pdfs` sorted and top-level only; no
  direct `SourceFile(...)` calls in the package.
- `test_ingest.py` (10): name order; bad file isolated; duplicate skipped; duplicate never opened
  (fake backend); unreadable file (`UNREADABLE_FILE`); empty pages in report; CLI writes JSONL;
  CLI byte-identical across runs; empty folder writes nothing; missing folder exit 2.
- `test_pipeline.py` (8, fakes): one outcome per file in order; failure mid-document commits
  nothing; failed file doesn't make its copy a duplicate; lazy until iterated; failed vs empty pages;
  each run starts with no kept documents; the summary rejects unknown outcome types; a bug
  propagates.
- `test_corpus_writer.py` (4): committed documents written; a raising document dropped; nothing
  written with 0 documents; nothing written when the run raises.

Test doubles live in `tests/support.py`: `FakeBackend` (scripted pages or exceptions, records opens),
`ListSink` (records commits and rollbacks), and helpers `extract`, `ingest`, `write_files`.

**[P2] To add:** rollback truncates to the document's start; temps deleted and old output intact
after an exception; second concurrent run refused with exit 3; folder `fsync` called after the swap;
exit 3 on an unexpected exception; change `test_cli_empty_folder_writes_nothing` from "output folder
doesn't exist" to "no JSONL files written" (LLD D-11); no file open while `run()` is suspended;
calling `ExtractedDocument.pages()` after its `with` block has closed raises a clear error instead of
"I/O operation on closed file" (code review finding 4, 2026-12-09); `tracemalloc` peak doesn't grow
with the number of same-size documents; record the measured peak for a 300-page document here.

**[P3] To add:** AES-128/256 with empty password; AES-256 with a real password; broken page tree;
missing page objects (`NO_PAGES`); `DependencyError` at open and on a page (fake backend) →
`MISSING_DEPENDENCY`, not empty pages; translation-table order; `.PDF` found; "1 page" / "2 pages";
failed pages listed separately. Byte-corrupting tests first assert the bytes they replace exist.
The golden snapshot is regenerated deliberately and the report diff reviewed.

## 9. Patterns

Used, each for a demonstrated problem: **adapter** (`PypdfBackend`: pypdf's API and exceptions stop
at one module); **dependency inversion with constructor injection** (`PdfBackend`, `CorpusSink`,
wired in `main`: fakes in tests, swappable storage); **generators** (streaming, bounded memory);
**unit of work** (`sink.document`: all-or-nothing documents); **result objects** (three outcomes,
consumers decoupled); **factory method** (`SourceFile.from_path`: identity only from bytes).

Considered and rejected: a **Strategy** class hierarchy for normalization (a function parameter
already is one); a **Chain of Responsibility** for text sources (only one source until OCR);
an **Observer**/event bus for progress (iterating outcomes already decouples consumers); separate
**exception subclasses** per reason (they differ only in data).

## 10. Glossary

- **Adapter:** wraps a library and presents our interface instead of the library's.
- **Composition root:** the one place (`main`) where concrete classes are created and connected.
- **Dependency injection:** passing collaborators into a constructor instead of creating them inside.
- **Generator:** a function using `yield`; produces items one at a time, only when asked.
- **Protocol:** a Python interface checked by shape (the methods exist), not by inheritance.
- **Unit of work:** a group of writes committed together or not at all; **rollback** undoes one.
- **Atomic replace:** `os.replace` within one filesystem; readers see the old or the new file, never a mix.
- **Advisory lock:** `fcntl.flock`; only processes that also ask for the lock are stopped by it.
