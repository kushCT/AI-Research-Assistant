# Low-Level Design: Feature 1, PDF → pages

**Status (2026-12-09).** This design is approved. Phase 1 (the restructure) is implemented
and approved; Phases 2 and 3 are approved but not implemented. Every behaviour below
that only exists from a later phase is marked *(Phase 2)* or *(Phase 3)*; everything else
describes the code as it is today.

Exact signatures, algorithms, the full exception mapping, edge cases and test cases are in
[LLD_TECHNICAL_NOTES.md](LLD_TECHNICAL_NOTES.md). If the two documents disagree, this one wins
and the disagreement is a bug to fix.

---

## 1. Overview and purpose

Feature 1 turns a folder of PDFs into one record per physical page. Each record says which
document it came from, which page it is, what page number is printed on it, and what text it
contains.

Every later feature stands on these records. When the assistant eventually answers "panels
are cleaned twice a year (manual.pdf, p. 4)", both the page reference and the quoted text come
from here, and Feature 5 verifies the quote against this text. A page that is lost, mislabelled
or garbled here cannot be repaired downstream. That is why this feature favours being
predictable and honest about failures over being clever.

The first version worked on the sample PDFs, but its review found real weaknesses: some PDFs
crash the whole run, memory grows with the size of the pile, output files can be left
half-written, and failure cases could only be tested by hand-crafting broken PDFs. This design
restructures the code so each of those problems has one clear owner, and fixes them in three
phases (§10).

## 2. Scope and requirements

The input is a folder. Every PDF directly inside it (not in subfolders) is processed in
file-name order; *(Phase 3)* the extension check becomes case-insensitive so `REPORT.PDF` is
included. Each document is identified by the SHA-256 hash of its bytes, its `doc_id`: renaming
a file keeps its identity, changing a single byte gives it a new one. Files with identical bytes
are detected by hash before any parsing, and only the one whose name sorts first is kept.

For each document we produce one page record per physical page, in order, including pages with
no text (blank or scanned). Dropping those would leave gaps in the page numbering and hide the
fact that a document needs OCR. Each page carries both its physical number and the label printed
on it, read from the PDF's page-label table when one exists. PDFs encrypted only to restrict
printing or copying (an empty open password) must open; *(Phase 3)* this includes AES
encryption, which needs the `cryptography` library.

The run ends with a report: which documents were ingested, which files were duplicates, which
failed and why, which pages had no text, and *(Phase 3)* which pages failed to extract, listed
separately from pages that are simply empty.

The design must also guarantee some qualities, and most of this document exists to deliver
them:

- **Deterministic output.** The same folder always produces byte-identical files. Caching,
  evaluation and the project's "no guessing" principle all depend on it.
- **Failure isolation.** One bad file never stops the run; one bad page never loses its
  document.
- **Bounded memory** *(Phase 2)*. Memory must not grow with the number of PDFs, and no PDF is
  loaded into memory whole.
- **Safe output** *(Phase 2)*. An interrupted run never leaves half-written output; a document
  that fails part-way leaves nothing behind.
- **Replaceable PDF library.** Switching away from pypdf changes one module.
- **Testable failures.** "Page 2 raises" or "a library is missing" can be tested without
  building broken PDFs.
- **No LLM.** Page text comes only from deterministic code, so quote verification later
  compares the model against the document, not against the model's own transcription.

The command line is `python -m research_assistant.ingest <folder> [--out data]`. The output
folder is relative to the current directory. Exit codes: 0 when output was written, 1 when no
PDF was readable (existing output is kept, LLD D-4), 2 when the input folder does not exist,
and *(Phase 2)* 3 when the run aborted for any other reason, including another run holding the
output folder's lock (LLD D-8, D-12).

Out of scope: OCR, tables, headings, incremental ingest, parallel extraction, and storage other
than JSONL. Section 4 notes where each would plug in.

## 3. High-level component architecture

```mermaid
flowchart TD
    CLI["ingest.py<br/>main · IngestPipeline · report"]
    SRC["source_files.py<br/>find PDFs · SourceFile identity"]
    EXT["extractor.py<br/>PageExtractor · PdfBackend interface"]
    PYPDF["pypdf_backend.py<br/>PypdfBackend (only pypdf user)"]
    OUT["corpus_writer.py<br/>CorpusSink interface · JsonlCorpusWriter"]
    SHARED["models.py · errors.py · text_normalization.py<br/>(used by all, depend on nothing)"]
    CLI --> SRC
    CLI --> EXT
    CLI --> OUT
    EXT -. "interface implemented by" .-> PYPDF
    CLI -- "main wires" --> PYPDF
```

Two ideas shape this layout.

**Code that needs a library depends on an interface it defines, not on the library.** The
extractor needs "something that opens a PDF and hands me its pages one at a time", so it defines
that as a small interface, `PdfBackend`. `PypdfBackend` implements it, and it is the only module
that imports pypdf. The output side is the same: the pipeline needs "somewhere to put a
document's pages", defined as `CorpusSink`, and JSONL is today's implementation. Swapping pypdf
or moving to SQLite means writing one new class.

**Collaborators are passed in, not created inside (dependency injection).** The pipeline
receives its extractor and sink; only `main` chooses the real implementations. This exists for
one concrete reason, testing:

```python
pipeline = IngestPipeline(PageExtractor(PypdfBackend()), sink)                 # main
pipeline = IngestPipeline(PageExtractor(FakeBackend({...})), ListSink())        # a test
```

A fake backend scripts "page 2 raises" in one line, where the old code needed a deliberately
corrupted PDF file.

## 4. Component responsibilities

**`models.py`** holds the two stored records, `Document` and `Page`, with no logic and no
imports, so any module can use them without pulling in PDF code.

**`errors.py`** defines `PdfExtractionError`, the one error type meaning "this file cannot be
ingested", with a `reason` field (not a PDF, needs a password, …) and a `detail` string. The
reasons differ only in data, so they are values of one field rather than separate exception
classes; the report can group by reason and tests can check it without matching text.

**`text_normalization.py`** holds `normalize_text`. It is separate because Feature 3 must
normalize search queries and Feature 5 must normalize LLM quotes with exactly the same rules,
without importing PDF code to clean a string.

**`source_files.py`** decides which files exist and who they are. `SourceFile` pairs a path with
its `doc_id` and can only be created by hashing the file (LLD D-2), so a `doc_id` can never be
supplied by mistake.

**`extractor.py`** turns a `SourceFile` into a `Document` and its `Page`s using whatever backend
it was given: it attaches identity, applies normalization, and passes each page's extraction
error along. It defines `PdfBackend` because it is the module that needs it. Future extraction
steps, such as OCR for pages without text, belong here.

**`pypdf_backend.py`** is everything pypdf-specific: opening files, empty-password decryption,
reading page labels, and translating every pypdf exception into `PdfExtractionError`. In
pattern terms it is an adapter; its value is that pypdf's API and exceptions stop at this file.

**`corpus_writer.py`** decides how output is saved. Its interface is a unit of work: "give me a
writer for this document; if the block finishes, keep the document; if it raises, drop it".
*(Phase 2)* The JSONL implementation streams to temporary files, rolls back failed documents and
publishes at the end (§8).

**`ingest.py`** runs the flow. `IngestPipeline` takes each file through hash → duplicate check →
extract → save and returns one outcome per file: `Ingested`, `Duplicate` or `Failed`.
`IngestSummary` turns outcomes into the report, and `main` wires everything and prints.
Returning outcomes instead of printing keeps the pipeline unaware of who consumes them: the
report, a future progress line and the tests all read the same results.

Future work plugs in without editing the core: OCR inside the extractor, a new store as another
`CorpusSink`, another PDF library as another `PdfBackend`, incremental ingest by starting the
pipeline with the `doc_id`s already on disk.

## 5. Data models and contracts

The stored records are unchanged from the first version. `documents.jsonl` has one line per
document:

```json
{"doc_id": "f7a732e9…fade38d", "file_name": "03_report_front_matter.pdf", "num_pages": 9}
```

`pages.jsonl` has one line per page. Here, physical page 4 is printed as "1" because the report
numbers its front matter i–iii; the scanned page shows how an empty page is kept:

```json
{"doc_id": "f7a732e9…fade38d", "file_name": "03_report_front_matter.pdf", "page_label": "1", "page_number": 4, "text": "AI Research Assistant — Synthetic test document PDF page 4\nExecutive summary\n…"}
{"doc_id": "31aa473f…4ada4fb", "file_name": "04_scanned_image_only.pdf", "page_label": "1", "page_number": 1, "text": ""}
```

(`doc_id`s and text are shortened here; the real values are 64-character hashes and full text.)

`page_number` is the page's identity. `page_label` is what a human sees printed, and it is
reported exactly as the PDF states it, never "corrected" from the table of contents. Every page
carries its own `doc_id` and `file_name`, so a page never needs a lookup to be cited. *(Phase 3)*
`num_pages` is always at least 1, because a PDF with no pages fails (LLD D-3).

Some objects exist only during a run. A backend yields **raw pages**: number, label, unnormalized
text, and an error message if extracting that page raised. The extractor turns each into an
**extracted page**, which is the final `Page` plus that error. The error travels next to the page,
not inside it, on purpose: putting it in `Page` would change the stored format and break
byte-identical output. Each file ends as one **outcome**: `Ingested` (with the numbers of empty
and failed pages), `Duplicate` (naming the file it duplicates) or `Failed` (reason and detail).

Three promises hold the components together:

- **One outcome per file, in order.** The pipeline never raises for a problem with a particular
  file; it returns `Failed`. Anything else, such as a bug in our code or a full disk, is not the
  file's fault and is allowed to propagate (§7).
- **A document is saved completely or not at all.** The sink commits a document only if its
  block finishes without an exception.
- **Pages are read while the PDF is open.** Opening a PDF gives a handle that is valid only
  inside its `with` block, so all page reading happens inside it and the file is always closed
  afterwards, even on error.

## 6. End-to-end execution flow

```mermaid
sequenceDiagram
    participant M as main
    participant P as IngestPipeline
    participant E as PageExtractor
    participant B as PypdfBackend
    participant W as CorpusSink
    M->>P: next outcome?
    P->>P: hash file → SourceFile; seen this doc_id? (no)
    P->>E: open(source)
    E->>B: open(path)
    P->>W: document(doc)
    loop one page at a time
        B-->>E: raw page
        E-->>P: extracted page
        P->>W: add(page)
    end
    P->>W: block ends → commit
    P->>P: remember doc_id as kept
    P-->>M: Ingested
```

Take a folder with four files: `a.pdf` (a good 3-page document), `b.pdf` (a byte-for-byte copy of
`a.pdf`), `c.pdf` (corrupt) and `d.pdf` (one scanned page).

`main` lists the PDFs in name order, opens the writer and asks the pipeline for outcomes one at a
time. For `a.pdf`, the pipeline hashes the file in 64 KiB blocks; the `doc_id` is new, so the
backend opens the PDF, decrypts it if needed and, *(Phase 3)* before any page is read, loads the
page list and checks it isn't empty. Pages then flow one at a time from backend to extractor to
writer. When the last page is written the document commits, the pipeline records "this `doc_id`
is kept as `a.pdf`", and `main` receives `Ingested`.

`b.pdf` hashes to the same `doc_id`, so it becomes `Duplicate(kept: a.pdf)` without ever being
opened as a PDF. `c.pdf` fails while opening; the backend translates pypdf's error into
`PdfExtractionError`, the writer drops anything written for it, and the outcome is `Failed`. The
run carries on. `d.pdf` is ingested normally, and its page appears in the report as having no
text. At the end the writer publishes the output (§8) and `main` prints the report.

Two details in this flow are deliberate. The pipeline remembers a `doc_id` only after its document
commits: if it remembered `c.pdf` before failing, a later identical copy of `c.pdf` would be
skipped as a duplicate of something never ingested. And `run()` is a generator that produces one
outcome per request and pauses between files, never while a PDF is open. So if the caller stops
early (Ctrl-C, an exception), no file handle is left open. Phase 2 must keep that property.

## 7. Error handling and failure recovery

Failures are handled at three levels, and the rule behind them is to give up on as little as
possible without hiding anything.

**A bad page** is absorbed. Its text becomes empty, the rest of the document is kept, and the
page is counted as failed rather than empty, so a crash is never mistaken for a blank page.
*(Phase 3: the report lists failed and empty pages separately; until then both appear under
"no text".)*

**A bad file** becomes a `Failed` outcome with a reason, and the run continues. The reasons are:
the file cannot be read (permissions, or it vanished mid-run); it is not a readable PDF (not a
PDF, empty, truncated or *(Phase 3)* a broken page list); it needs a password we don't have; and
*(Phase 3)* it uses an unsupported feature, needs a library that isn't installed, or has no pages.

**Anything else aborts the run**: a bug in our code, a full disk, an interrupt. These are not any
file's fault, so turning them into "this PDF is broken" would be a false diagnosis. Nothing is
published and the previous output stays in place. Today that holds for an abort during
extraction; an abort during the final write can still leave partial files until Phase 2 makes the
write atomic (§8). *(Phase 2)* `main` reports the error on stderr with its traceback and exits
with code 3 (LLD D-8).

Library errors are translated at the library boundary. pypdf has its own exception classes; if
they reached `ingest.py`, the pipeline would depend on pypdf, and any exception we forgot would
crash the run. So the backend catches them and raises `PdfExtractionError` with a reason, keeping
the original attached (`raise ... from e`) so the traceback still shows the root cause. One
subtlety sets the order of checks: pypdf's "wrong password" exception is a subclass of its general
"cannot read PDF" exception, so the password check must come first or a password problem is
reported as a corrupt file.

The choice between catching specific and broad exceptions follows one rule. Where the handler
states a diagnosis ("not a readable PDF"), catch only the exceptions that really mean that. Where
a failure is confined to one page and no diagnosis is claimed, a broad catch is acceptable,
because the ways a malformed page can fail cannot all be listed. A missing library is the
exception to the exception: it is not a page problem, so *(Phase 3)* it fails the whole file with
a clear message instead of silently producing empty pages.

Two situations around the source files are handled deliberately. If a file is deleted after
hashing but before opening, the run continues with that file failed; today the message wrongly
says "not a readable PDF", and *(Phase 3)* the full error mapping reports "cannot read file". If a
file is edited between hashing and parsing, its `doc_id` describes the old bytes while the text
comes from the new ones. Detecting this would mean reading every file twice, so it is an accepted
risk (LLD D-10).

For debugging, each failure carries the library's original message in `detail`, which the report
prints, and unexpected errors keep their full traceback. pypdf's own log warnings are switched off
so the report stays readable; whether to add a switch that turns them back on is an open question
(§11).

## 8. Storage and memory considerations

**Today (Phase 1)** the writer collects every committed document and page in memory and writes
both files when the run ends, only if at least one document was committed. A failed document is
simply never added. This is the same behaviour as before the restructure, kept on purpose so
Phase 1 changed structure only.

**From Phase 2**, pages stream to disk and the output is published in one step at the end. The
writer opens hidden temporary files next to the real ones and, for each document, remembers how
long the pages file was before the document started. Here is the run from §6, seen from the
writer:

```
run starts   lock the output folder; create .pages.jsonl.tmp and .documents.jsonl.tmp
a.pdf        note position → write p1 p2 p3 → commit: append a's document line
c.pdf        note position → write p1 → fails → truncate the file back to the noted position
d.pdf        note position → write p1 → commit
run ends     fsync temp files → replace pages.jsonl, then documents.jsonl → fsync the folder
run aborts   delete the temp files; the previous output is untouched
```

Rolling back by truncating means nothing has to be buffered in memory to undo a document. The
temp files live in the same folder as the targets because replacing a file within one filesystem
(`os.replace`) is atomic: a reader sees the old file or the new one, never a mixture. The `fsync`
calls make the result survive a power cut: the files' contents before the swap, the folder entry
after it (LLD D-9).

The guarantees, stated precisely: each document is all-or-nothing; the output changes only when a
run finishes successfully with at least one document; and an interrupted run, whether by an
exception, Ctrl-C or a full disk, leaves the previous output intact. If the process is killed
outright, leftover temp files are overwritten by the next run. One gap is accepted: there are two
files, so two replacements. A crash in the microseconds between them pairs the new pages file with
the old documents file (LLD D-6). A manifest file or SQLite transactions would close it if it
ever matters.

Two runs writing to the same output folder would destroy each other's temp files, so *(Phase 2)*
a run holds an exclusive lock on a hidden lock file in the output folder and a second run fails
immediately with "another ingest is running" and exit code 3 (LLD D-7, D-12). The lock uses
`fcntl.flock`, which works on macOS and Linux but not Windows. Because the lock lives in the output
folder, the folder is created at the start of every run and stays even if nothing is published
(LLD D-11).

**Memory.** Today the whole pile's pages are held until the end, and pypdf reads each PDF fully
into memory because it is given a path (verified in pypdf's source). From Phase 2, pages are
written and released one at a time, and the backend gives pypdf an open file handle, so it reads
only the parts it needs. What remains is pypdf's cache of the parts of the current document it has
already parsed, released when that document closes. Peak memory is therefore bounded by the
largest single document rather than by the number of documents. Phase 2 measures this, including
on a 300-page file, rather than assuming it.

## 9. Testing strategy

The first thing to trust is that nothing changes by accident. A golden test ingests the sample
PDFs and compares both output files and the report, byte for byte, with a snapshot captured before
the restructure. It must pass unchanged through Phases 1 and 2; Phase 3 changes the report on
purpose, so its snapshot is regenerated deliberately and the difference reviewed.

The pipeline's promises are tested with a fake backend and an in-memory sink, because those tests
need precise control over failures: a duplicate is never opened, a failure on page 2 leaves
nothing of the document behind, a failed file doesn't make its copy a duplicate, nothing happens
until outcomes are requested, failed pages are counted separately from empty ones, and a bug
propagates instead of being reported as a broken file.

The pypdf backend is tested with real, awkward PDFs generated in each test: RC4 and AES
encryption with and without a password, broken page lists, empty and truncated files. Tests that
corrupt PDF bytes first check that the bytes they replace exist, so a change in the test-PDF
generator fails loudly instead of silently testing nothing.

The writer is tested for its guarantees: rollback cuts back to exactly the right place, an
exception publishes nothing, a second concurrent run is refused, and old output survives. Memory
is tested by checking that ingesting more documents of the same size does not raise peak memory.

## 10. Implementation phases

Each phase is reviewed and approved before the next starts. Behaviour changes are written
test-first.

**Phase 1, restructure: implemented and approved 2026-12-09.** The code is split into the modules of §4
with the interfaces and injection of §3; `normalize_text` moved; `PdfExtractionError` gained a
reason (the three reasons the code can currently produce); `SourceFile` replaced hashing each file
twice (LLD D-2); the report is built from outcomes. Output and report are byte-identical to before,
confirmed by the golden test.

**Phase 2, streaming and safe writing: approved.** Open PDFs by file handle; stream pages to temp
files with rollback, `fsync` and the final swap; the output-folder lock; exit code 3 for aborted
runs; memory tests and measurements. Output and report stay identical; the visible changes are that
an interrupted run no longer damages existing output, a concurrent run is refused, aborted runs
exit with 3, and an empty input folder leaves an empty output folder behind (LLD D-11).

**Phase 3, robustness: approved.** Add `cryptography` via `pypdf[crypto]` (LLD D-5); translate every
library error, including missing libraries and broken page lists; treat 0-page PDFs as failed (LLD
D-3); report failed pages separately from empty pages; accept `.PDF`; print "1 page" rather than "1
pages". These change the report on purpose.

## 11. Architectural decisions and known limitations

These IDs belong to this LLD. `ARCHITECTURE.md` has its own decisions numbered D1–D8 (for example,
ARCHITECTURE D3 is SHA-256 identity), so always write "LLD D-3" or "ARCHITECTURE D3" when
referring to one.

Already in force and unchanged by this design: the decisions in `ARCHITECTURE.md` (page as the unit
of citation, two page numbers, SHA-256 identity, keeping empty pages, deterministic normalization,
JSONL rebuilt each run, failure isolation, pypdf). The duplicate check before parsing was
implemented and approved on 2026-12-09.

- **LLD D-1, restructure into these components in three phases.** Approved 2026-12-09. Phase 1
  implemented and approved.
- **LLD D-2, hash each file once, through `SourceFile`.** Confirmed 2026-12-09; implemented in
  Phase 1. It replaces the earlier approved choice of hashing twice so a caller could never pass a
  wrong `doc_id`: `SourceFile` keeps that guarantee by only being created from the file's bytes.
  Python cannot make a constructor private, so a test checks no code calls it directly.
- **LLD D-3, a PDF with no pages fails** ("no pages found") instead of being ingested with a
  warning, because it contributes nothing and accepting it silently hides that. Confirmed; Phase 3.
- **LLD D-4, keep existing output when nothing is readable** (exit 1) rather than clearing it.
  Losing yesterday's good output because today's folder was wrong is worse than output that doesn't
  match the folder. Confirmed; current behaviour, preserved by Phase 2.
- **LLD D-5, add `cryptography` through `pypdf[crypto]`**, because AES-encrypted PDFs are common and
  otherwise crash the run or come out empty. Approved; Phase 3.
- **LLD D-6, accept the non-atomic swap of two files** (§8). Approved; Phase 2.
- **LLD D-7, lock the output folder for the duration of a run** so concurrent runs can't corrupt
  each other. Unique temp names alone were rejected because the two runs' final swaps could still
  interleave. Approved 2026-12-09; Phase 2.
- **LLD D-8, exit code 3 when a run aborts unexpectedly**, so scripts can tell "your folder had
  nothing usable" (1) from "the tool failed" (3). Approved 2026-12-09; Phase 2.
- **LLD D-9, `fsync` the output folder after the swap**, so the swap survives a power cut. Approved
  2026-12-09; Phase 2.
- **LLD D-10, accept that a file edited between hashing and parsing is not detected.** Detecting it
  costs a second read of every file for a very rare case. Confirmed 2026-12-09.

- **LLD D-11, the output folder and its hidden lock file are left in place even when nothing is
  published.** The lock (LLD D-7) and the temp files need the folder at the start of a run, so an
  empty input folder now leaves an empty output folder (plus `.ingest.lock`) instead of none.
  Removing a folder the run created was rejected: deleting the lock file while another run may be
  opening it reintroduces the race the lock exists to prevent. The existing test changes from "no
  output folder" to "no JSONL files written". Approved 2026-12-09; Phase 2.
- **LLD D-12, a run refused because another run holds the lock exits with code 3**, like any other
  run-level failure: nothing was written and the tool, not the input, is the problem. Approved
  2026-12-09; Phase 2.

**Open question**

- *A `--verbose` switch* that re-enables pypdf's warnings for debugging. Not needed yet; revisit when
  real PDFs produce failures that the `detail` text doesn't explain.

**Known limitations** that remain after all three phases: no OCR; reading order follows the order
the PDF draws text; tables are flattened and headings aren't detected; headers, footers and
mid-sentence line breaks stay in the text; near-duplicates aren't detected; printed labels may
disagree with the document's own table of contents; only the top level of the folder is scanned;
the lock does not work on Windows.
