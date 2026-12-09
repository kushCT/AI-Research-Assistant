# LLD technical notes: Feature 1, PDF → pages

Implementation detail for [feature-1-pdf-to-pages.md](feature-1-pdf-to-pages.md): signatures,
contracts, the exception mapping, algorithms, edge cases and test cases. The design reasoning
lives in the main LLD and is not repeated here. If the two disagree, the main LLD wins.

Every item is marked **[P1]**, **[P2]** or **[P3]** (the phase that implemented it; all approved)
or **[deferred]** (designed, postponed until a measured need; see main LLD §8 and §10). Decision IDs
refer to the main LLD's §11.

---

## 1. Signatures

### `errors.py` [P1]
```python
class FailureReason(Enum):
    UNREADABLE_FILE = "cannot read file"
    NOT_A_PDF = "not a readable PDF"
    PASSWORD = "encrypted with a password"
    NO_PAGES = "no pages found"                              # [P3] LLD D-3
    # [deferred] UNSUPPORTED = "uses an unsupported PDF feature"
    # [deferred] MISSING_DEPENDENCY = "needs a library that isn't installed"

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
def find_pdfs(folder: Path) -> list[Path]   # top level, sorted by name (case-sensitive order)
                                            # [P3] iterdir() + suffix.lower() == ".pdf"
                                            # (glob's case_sensitive=False needs Python 3.12)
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
- Raises only `PdfExtractionError` for the file problems we know about (§3.1). A library error not
  in §3.1 propagates and crashes the run, loudly, on purpose.
- Inside the `with` block the file is open and decrypted if needed. [P3] The page list has been
  loaded inside the translation boundary and `num_pages ≥ 1` (LLD D-3).
- Pages must be consumed inside the `with` block. [deferred: file-handle reading] The file handle
  would be closed when it exits.
- `iter_pages()` yields exactly `num_pages` items in physical order. It never raises for a single
  bad page (it yields `RawPage(text="", error=...)`).

**`PageExtractor.open(source)`**: builds `Document(source.doc_id, source.file_name,
opened.num_pages)`; maps each `RawPage` to `ExtractedPage(Page(..., text=normalize(raw.text)),
raw.error)`; holds no state between documents.

**`CorpusSink.document(doc)`**: commits the document and its pages on normal exit; on exception
nothing of the document remains and the exception propagates. Documents commit in the order their
blocks complete.

**`IngestPipeline.run(paths)`**: a generator; nothing happens until iterated. Exactly one outcome per
path, in order. Never raises for a per-file problem. Any other exception propagates. No file is open
while the generator is suspended (`_ingest_one` finishes each file before the `yield`); any future
streaming change must keep this.

**`SourceFile`**: `doc_id == file_sha256(path)` at construction. Only `from_path` constructs it; a
test scans the package for direct calls.

**`main`**: exit 0 written, 1 nothing readable (existing output kept, LLD D-4), 2 folder missing.
Exceptions escaping the run are not caught: Python prints the traceback and exits with 1.
[deferred] 3 for any `Exception` escaping the run (LLD D-8); `KeyboardInterrupt` would still not
be caught.

**`JsonlCorpusWriter`** [P2]: on a clean exit with ≥ 1 committed document, the previous output is
replaced in full or (if anything fails before the first `os.replace`) left byte-for-byte intact;
no `.tmp` file remains in either case. A failure between the two replacements leaves new pages
with old documents (LLD D-6).

## 3. Error mapping

### 3.1 [P1, P3] Current translation in `PypdfBackend`
- `PdfReader(path)` raising `PdfReadError`, `ValueError` or `OSError` → `NOT_A_PDF` (detail = message).
  Note: `OSError` includes `FileNotFoundError`, so a file deleted after hashing is reported as
  `NOT_A_PDF`; `detail` shows the real cause. Accepted (main LLD §10).
- Encrypted: `decrypt("")` then `len(reader.pages)`; `FileNotDecryptedError`, `PdfReadError` or
  `NotImplementedError` → `PASSWORD`. Side effect: an encrypted file whose page list is broken is
  reported as `PASSWORD`, not `NOT_A_PDF` (rare; accepted).
- [P3] `_count_pages`: `len(reader.pages)` raising `PdfReadError` or `ValueError` → `NOT_A_PDF`
  (bug 6); a count of 0 → `NO_PAGES` (LLD D-3).
- Page labels: any exception → labels `1..n`.
- One page's `extract_text()`: any exception → `RawPage(text="", error="<Type>: <message>")`.
- Not translated: `DependencyError`. With `pypdf[crypto]` declared (LLD D-5) it only occurs in a
  broken install; it then crashes the run at open, or shows up per page as failed pages.

### 3.2 [deferred] Ordered translation table
Trigger: a real PDF raises a library error §3.1 doesn't handle.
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

`decrypt("")` returns `PasswordType.NOT_DECRYPTED` on a wrong password instead of raising; the
current code relies on the following `len(reader.pages)` raising instead (tested for RC4 and
AES-256 with a real password).

## 4. Memory per stage

| Stage | [P1, P2] today | [deferred] streaming design |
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
    reader = self._open_reader(path)               # PdfReader(path) + empty-password decrypt (§3.1)
    num_pages = self._count_pages(reader, path)    # page list loaded inside the boundary; 0 -> NO_PAGES
    yield _PypdfDocument(reader, num_pages, self._read_labels(reader))

def _count_pages(reader, path) -> int:
    try:
        num_pages = len(reader.pages)              # first touch: pypdf parses the page list lazily
    except (PdfReadError, ValueError) as e:
        raise PdfExtractionError(FailureReason.NOT_A_PDF, path.name, str(e)) from e
    if num_pages == 0:
        raise PdfExtractionError(FailureReason.NO_PAGES, path.name)          # LLD D-3
    return num_pages
```
`_PypdfDocument` receives `num_pages` instead of computing it; before P3 its `len(reader.pages)` was
where bug 6 escaped.

### 5.3 [P1] `JsonlCorpusWriter`: committing documents
`document(doc)` yields a list-backed writer (`_PendingPages`); after the block exits normally it
appends the document and its pages to in-memory lists. If the block raises, the pending list is
discarded: that is the whole rollback. `__exit__` publishes (§5.4) only if there was no exception
and `committed_documents > 0`; the output folder is created only then.

### 5.4 [P2] `JsonlCorpusWriter._publish`
```python
self._out_dir.mkdir(parents=True, exist_ok=True)
temp_documents = <out>/.documents.jsonl.tmp       # _temp_path(): fixed hidden name, same folder
temp_pages     = <out>/.pages.jsonl.tmp
try:
    _write_jsonl(documents, temp_documents)        # json.dumps(asdict(r), ensure_ascii=False,
    _write_jsonl(pages, temp_pages)                #   sort_keys=True) per line, UTF-8
    os.replace(temp_pages, pages.jsonl)            # atomic per file, not as a pair (LLD D-6)
    os.replace(temp_documents, documents.jsonl)
finally:
    temp_documents.unlink(missing_ok=True)         # also on Ctrl-C; no-op after success
    temp_pages.unlink(missing_ok=True)
```
Known side effects of replacing instead of overwriting: the new files get default permissions
(not those of the old files), and a symlinked output file is replaced by a regular file.

### 5.5 [deferred] Streaming writer
Kept for when memory must be bounded (trigger in main LLD §8). Open the temp files at the start;
`document(doc)` notes `offset = pages_tmp.tell()`; `add(page)` writes the line immediately
(binary mode, UTF-8 encoded); a document that raises is rolled back with `truncate(offset)` +
`seek(offset)`; the document line is written on commit. Needs file-handle reading in the backend,
a clear error for `ExtractedDocument.pages()` after its `with` block closed, and a `tracemalloc`
test. `fsync` (LLD D-9, withdrawn) and the `fcntl` lock (LLD D-7, deferred) are independent of it.

### 5.6 Determinism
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

"Today" is the code after Phase 3; "Before" is where it differed earlier. † = verified by
experiment or test on 2026-12-09; ‡ = from reading the code.

| Input | Today | Before / deferred |
|---|---|---|
| Normal text PDF † | OK | |
| Image-only page † | `""`, listed as no text | |
| Byte-identical copy † | `Duplicate`, never opened | |
| Not a PDF / empty / truncated † | `NOT_A_PDF` | |
| RC4, empty password † | opens | |
| RC4, real password † | `PASSWORD` | |
| AES-128, empty password † | opens, text extracted | before P3: every page `""`, listed as "needs OCR" |
| AES-256, empty password † | opens, text extracted | before P3: run crashed (`DependencyError`) |
| AES-256, real password † | `PASSWORD` | before P3: run crashed |
| Broken page list (`/Kids` not an array) † | `NOT_A_PDF`, run continues | before P3: run crashed (bug 6) |
| Page list not recognised, 0 pages † | `NO_PAGES` | before P3: ingested as "0 pages", exit 0 |
| Encrypted and broken page list ‡ | `PASSWORD` (wrong reason; rare, accepted) | |
| No read permission † | `UNREADABLE_FILE` | |
| File deleted after hashing, before opening ‡ | `NOT_A_PDF`, `detail` shows the cause | accepted, not planned |
| File edited between hashing and parsing ‡ | `doc_id` of the old bytes | accepted (LLD D-10) |
| One page raises during extraction † | `""`, listed as "failed to extract" | before P3: listed as no text |
| `cryptography` missing (broken install), AES file † | crash or failed pages | [deferred] `MISSING_DEPENDENCY` |
| Malformed page-label table ‡ | labels `1..n` | |
| `REPORT.PDF`, `x.Pdf` † | ingested; uppercase sorts first | before P3: silently ignored |
| Error while writing the temp files, e.g. disk full † (tested with an unserializable page) | temps deleted, old output byte-for-byte intact; traceback, exit 1 | before P2: partial files (bug 3); [deferred] exit 3 |
| Ctrl-C or kill during extraction ‡ | nothing written (publishing happens at the end) | |
| Ctrl-C during the final write ‡ | temps deleted, old output intact | |
| Kill (`kill -9`) during the final write ‡ | old output intact; a leftover `.tmp` is overwritten by the next run | |
| Failure or crash between the two replacements † | new `pages.jsonl`, old `documents.jsonl` (LLD D-6) | detected on load by `corpus.load_corpus` (Feature 2) |
| Power cut shortly after a run ‡ | newest output may be lost; re-run ingest | LLD D-9 withdrawn |
| Two runs, same `--out` ‡ | they share temp names; output can be a mixture | [deferred] second run refused (LLD D-7) |
| Empty input folder ‡ | exit 1; output folder not created | |

## 8. Test cases

**Implemented: 50 tests** (P1: 40, P2: 3, P3: 7).
- `test_golden.py`: `pdfs/` output and report byte-identical to `tests/golden/` (captured before
  the restructure).
- `test_text_normalization.py` (4): ligatures, whitespace, NUL, idempotence.
- `test_extraction.py` (15): one page per physical page; empty page kept; `doc_id` is the content
  hash; deterministic; page labels; a page whose extraction raises is kept as `""` with its error
  (real backend); not a PDF (`NOT_A_PDF`); truncated; [P3] broken page list (`NOT_A_PDF`, pypdf's
  message kept in `detail`); 0 pages (`NO_PAGES`); password (`PASSWORD`); empty-password RC4
  opens; [P3] AES-128 and AES-256 with an empty password open (one parametrized test); AES-256
  with a real password (`PASSWORD`).
- `test_source_files.py` (4): `SourceFile` id is the hash; `find_pdfs` sorted and top-level only;
  no direct `SourceFile(...)` calls in the package; [P3] any case of `.pdf` accepted, `x.pdf.txt`
  and `y.pdfx` rejected, uppercase sorts first.
- `test_ingest.py` (11): name order; bad file isolated; [P3] broken page list isolated (good file
  still ingested); duplicate skipped; duplicate never opened (fake backend); unreadable file
  (`UNREADABLE_FILE`); empty pages in report; CLI writes JSONL; CLI byte-identical across runs;
  empty folder writes nothing; missing folder exit 2.
- `test_pipeline.py` (8, fakes): one outcome per file in order; failure mid-document commits
  nothing; failed file doesn't make its copy a duplicate; lazy until iterated; failed vs empty pages
  ([P3] exact report text, two headings); each run starts with no kept documents; the summary
  rejects unknown outcome types; a bug propagates.
- `test_corpus_writer.py` (7): committed documents written; a raising document dropped; nothing
  written with 0 documents; nothing written when the run raises; [P2] a successful write leaves no
  temp files; old output survives a failed write (fails mid-way through the pages temp file;
  failed on the old code); failure between the two replacements leaves new pages with old
  documents (pins the LLD D-6 limitation; if it starts failing, update the docs).

Test doubles live in `tests/support.py`: `FakeBackend` (scripted pages or exceptions, records opens),
`ListSink` (records commits and rollbacks), and helpers `extract`, `ingest`, `write_files`,
`corrupt_pdf` (asserts the bytes it replaces exist). `conftest.py`: `make_pdf`, `encrypt_pdf`
(`algorithm` = RC4-128, AES-128 or AES-256).

**[deferred] With the work it belongs to:** rollback truncates to the document's start; no file
open while `run()` is suspended; calling `ExtractedDocument.pages()` after its `with` block has
closed raises a clear error instead of "I/O operation on closed file" (code review finding 4,
2026-12-09; only reachable once PDFs are read by file handle); `tracemalloc` peak doesn't grow with
the number of same-size documents, and the measured peak for a 300-page document (streaming);
second concurrent run refused (lock); exit 3 on an unexpected exception; `DependencyError` →
`MISSING_DEPENDENCY` and translation-table order (§3.2); "1 page" / "2 pages" (regenerate the
golden snapshot deliberately and review the report diff).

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
- **Advisory lock** (deferred design): `fcntl.flock`; only processes that also ask for the lock are
  stopped by it.
