# Low-Level Design: Feature 1, PDF → pages

**Status (2026-12-09).** This design is approved. All three phases are implemented: Phase 1
(the restructure), Phase 2 (safe publishing) and Phase 3 (robustness); Phases 2 and 3 were
reduced in scope on 2026-12-09 (§10). Behaviour designed but postponed until a measured need is
marked *(deferred)*; everything else describes the code as it is today.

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
phases (§10). Memory growth is deliberately deferred until a real pile shows it matters (§8).

## 2. Scope and requirements

The input is a folder. Every PDF directly inside it (not in subfolders) is processed in
file-name order; the extension is matched in any case, so `REPORT.PDF` is included. Each document is identified by the SHA-256 hash of its bytes, its `doc_id`: renaming
a file keeps its identity, changing a single byte gives it a new one. Files with identical bytes
are detected by hash before any parsing, and only the one whose name sorts first is kept.

For each document we produce one page record per physical page, in order, including pages with
no text (blank or scanned). Dropping those would leave gaps in the page numbering and hide the
fact that a document needs OCR. Each page carries both its physical number and the label printed
on it, read from the PDF's page-label table when one exists. PDFs encrypted only to restrict
printing or copying (an empty open password) must open; this includes AES encryption, which
needs the `cryptography` library (installed through `pypdf[crypto]`, LLD D-5).

The run ends with a report: which documents were ingested, which files were duplicates, which
failed and why, which pages had no text, and which pages failed to extract, listed separately
from pages that are simply empty.

The design must also guarantee some qualities, and most of this document exists to deliver
them:

- **Deterministic output.** The same folder always produces byte-identical files. Caching,
  evaluation and the project's "no guessing" principle all depend on it.
- **Failure isolation.** One bad file never stops the run; one bad page never loses its
  document.
- **Safe output.** A run that fails or is interrupted never damages the previous output, and a
  document that fails part-way leaves nothing behind. One gap is accepted: the two output files
  are replaced one after the other, not as one transaction (LLD D-6, §8).
- **Bounded memory** *(deferred)*. Today memory grows with the total text of the pile. Bounding
  it by the largest document waits until a real pile is measured to need it (§8).
- **Replaceable PDF library.** Switching away from pypdf changes one module.
- **Testable failures.** "Page 2 raises" or "a library is missing" can be tested without
  building broken PDFs.
- **No LLM.** Page text comes only from deterministic code, so quote verification later
  compares the model against the document, not against the model's own transcription.

The command line is `python -m research_assistant.ingestion.ingest <folder> [--out data]`. The output
folder is relative to the current directory. Exit codes: 0 when output was written, 1 when no
PDF was readable (existing output is kept, LLD D-4), 2 when the input folder does not exist.
A run that aborts for any other reason prints Python's traceback and exits with Python's default
status, which is also 1; a separate code for that is deferred (LLD D-8).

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
normalize search queries with exactly the same rules, without importing PDF code to clean a string.
(Feature 5 turned out not to need it: the model copies quotes from normalized text, F5-1.)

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
The JSONL implementation keeps committed documents in memory and publishes both files at the
end through temporary files (§8).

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
carries its own `doc_id` and `file_name`, so a page never needs a lookup to be cited.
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
backend opens the PDF, decrypts it if needed and, before any page is read, loads the page list
and checks it isn't empty. Pages then flow one at a time from backend to extractor to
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
early (Ctrl-C, an exception), no file handle is left open. Any future streaming change must keep
that property.

## 7. Error handling and failure recovery

Failures are handled at three levels, and the rule behind them is to give up on as little as
possible without hiding anything.

**A bad page** is absorbed. Its text becomes empty, the rest of the document is kept, and the
page is counted as failed rather than empty, so a crash is never mistaken for a blank page. The
report lists the two under separate headings.

**A bad file** becomes a `Failed` outcome with a reason, and the run continues. The reasons are:
the file cannot be read (permissions); it is not a readable PDF (not a PDF, empty, truncated, or
a broken page list); it needs a password we don't have; or it has no pages (LLD D-3).

pypdf is lazy: it parses the page list the first time `reader.pages` is touched, so where an
error surfaces depends on when the code first asks, not on where the damage is in the file. The
backend therefore loads the page list inside its translation boundary, before anything is handed
out. Before Phase 3 that first touch happened outside it, and a broken page list crashed the whole
run (bug 6).

**Anything else aborts the run**: a bug in our code, a full disk, an interrupt. These are not any
file's fault, so turning them into "this PDF is broken" would be a false diagnosis. Nothing is
published and the previous output stays in place, whether the abort happens during extraction
or during the final write (§8). The exception is not caught: Python prints its traceback and
exits with status 1. *(deferred)* A distinct exit code 3, so scripts can tell this from "no
readable PDFs", waits until a script needs it (LLD D-8).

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
because the ways a malformed page can fail cannot all be listed. A missing library is not a page
problem, though: without `cryptography`, every page of an AES file failed and the file looked
scanned. The fix chosen was to make the library a declared dependency (LLD D-5), so it cannot be
missing in a correct install. *(deferred)* Translating pypdf's `DependencyError` into its own
reason, and a full ordered translation table, wait until a real PDF raises a library error we
don't handle (see the technical notes, §3.2).

Two situations around the source files are handled deliberately. If a file is deleted after
hashing but before opening, the run continues with that file failed; the message says "not a
readable PDF" while `detail` shows the real cause ("No such file or directory"). Reporting
"cannot read file" instead was judged not worth the change (§10). If a
file is edited between hashing and parsing, its `doc_id` describes the old bytes while the text
comes from the new ones. Detecting this would mean reading every file twice, so it is an accepted
risk (LLD D-10).

For debugging, each failure carries the library's original message in `detail`, which the report
prints, and unexpected errors keep their full traceback. pypdf's own log warnings are switched off
so the report stays readable; whether to add a switch that turns them back on is an open question
(§11).

## 8. Storage and memory considerations

**Rolling back a document.** The writer keeps the pages of the document being written in a small
pending list. Only when the document's block finishes without an exception are they added to the
run's committed records; if it raises, the list is discarded. Nothing has been written to disk at
that point, so there is nothing to undo.

**Publishing (Phase 2).** When the run ends without an exception and at least one document was
committed, the writer publishes both files in two stages:

```
1. write    .documents.jsonl.tmp and .pages.jsonl.tmp in full, next to the real files
2. replace  os.replace(.pages.jsonl.tmp → pages.jsonl), then (.documents.jsonl.tmp → documents.jsonl)
always      delete any temp file that is still there (after success there is none)
```

Before Phase 2 the real files were opened with `"w"`, which empties a file immediately, so a
failure during the write (full disk, Ctrl-C) destroyed the previous output and left a half-written
file (bug 3). Now nothing touches the real files until both temp files are complete. Each
`os.replace` is atomic: a reader sees the whole old file or the whole new one, never a mixture.
That holds only within one filesystem, which is why the temp files sit in the output folder and
not in `/tmp`. The temp file names are fixed, so a file left behind by a killed process (where
even the cleanup cannot run) is overwritten by the next run.

The guarantees, stated precisely: each document is all-or-nothing; the output changes only when a
run finishes successfully with at least one document (LLD D-4); and a run that fails before the
two replacements, whether by an exception, Ctrl-C or a full disk, leaves the previous output
byte-for-byte intact with no temp files.

**The accepted gap: two files, two replacements, no transaction (LLD D-6).** Each file is replaced
atomically; the pair is not. If the process dies between the two `os.replace` calls, or the second
one fails, `pages.jsonl` is new while `documents.jsonl` is old, and the first replacement cannot
be undone because the old pages file no longer exists. The window is two consecutive lines of
code, and re-running ingest repairs it. A test reproduces this state on purpose, so the limitation
is visible rather than assumed away. Closing it would need one output file, a manifest naming the
current pair, or SQLite transactions. Feature 2's `load_corpus` checks, when it loads the files, that
they agree (every page's `doc_id` is in `documents.jsonl` and page counts match `num_pages`), and
asks for a re-run if not.

**Not done, deliberately** (reviewed 2026-12-09; each waits for a concrete need):

- *Durability across a power cut* (`fsync`, LLD D-9). Without it, a power cut shortly after a run
  can lose the newest output. Not needed: `data/` can always be rebuilt from `pdfs/`.
- *Protection against two runs at once* (a lock, LLD D-7, D-11, D-12). Two runs writing the same
  output folder would share temp file names and could publish a mixture. Not needed while one
  person runs ingest by hand; needed if ingest is ever automated.

**Memory** *(deferred)*. The run holds the text of every committed page until it publishes, and
pypdf reads each PDF fully into memory because it is given a path (verified in pypdf's source);
that copy is released when the document closes. Text is about 2.7 KB per page on the synthetic 300-page test PDF,
so a pile of 10,000 pages needs tens of MB: an estimate, not a measurement. The designed remedy,
if a real pile needs it: stream pages to the temp file as they arrive (rolling back a failed
document by truncating the file to where it started), open PDFs by file handle so pypdf reads
only what it needs, and measure peak memory with `tracemalloc`. That bounds memory by the largest
single document, at the cost of more code and new failure modes (for example, reading pages after
the file has closed). Trigger: a real ingest run that is measurably slow or memory-hungry.

## 9. Testing strategy

The first thing to trust is that nothing changes by accident. A golden test ingests the sample
PDFs and compares both output files and the report, byte for byte, with a snapshot captured before
the restructure. It passed unchanged through all three phases: Phase 3's report change only
affects failed pages, which the sample PDFs don't have, and the "1 page" wording fix that would
have changed it was deferred. When the report wording does change, the snapshot is regenerated
deliberately and the difference reviewed.

The pipeline's promises are tested with a fake backend and an in-memory sink, because those tests
need precise control over failures: a duplicate is never opened, a failure on page 2 leaves
nothing of the document behind, a failed file doesn't make its copy a duplicate, nothing happens
until outcomes are requested, failed pages are counted separately from empty ones, and a bug
propagates instead of being reported as a broken file.

The pypdf backend is tested with real, awkward PDFs generated in each test: RC4 and AES
encryption with and without a password, broken page lists, empty and truncated files. Tests that
corrupt PDF bytes first check that the bytes they replace exist, so a change in the test-PDF
generator fails loudly instead of silently testing nothing.

The writer is tested for its guarantees: a failed document leaves nothing behind, an exception
publishes nothing, a failed write leaves the old output byte-for-byte intact with no temp files,
and a successful write leaves no temp files. One test deliberately reproduces the known gap
(failure between the two replacements) so the limitation is pinned, not hidden. *(deferred)*
Memory tests come with streaming, if it is ever needed.

## 10. Implementation phases

Each phase is reviewed and approved before the next starts. Behaviour changes are written
test-first.

**Phase 1, restructure: implemented and approved 2026-12-09.** The code is split into the modules of §4
with the interfaces and injection of §3; `normalize_text` moved; `PdfExtractionError` gained a
reason (the three reasons the code can currently produce); `SourceFile` replaced hashing each file
twice (LLD D-2); the report is built from outcomes. Output and report are byte-identical to before,
confirmed by the golden test.

**Phase 2, safe publishing: implemented and approved 2026-12-09.** The original Phase 2 (streaming,
file-handle reading, truncation rollback, `fsync`, a lock, exit code 3, memory benchmarks) was
re-evaluated against the code before implementation. Most of it solved problems the project does
not have yet, so the scope was reduced to the one real bug: publish through temp files and
`os.replace`, delete temp files on failure, keep the existing in-memory rollback, and document the
two-file gap. Only `corpus_writer.py` and its tests changed. Output and report are unchanged
(golden test). The rest is *(deferred)* with a trigger each (§8, §11).

**Phase 3, robustness: implemented and approved 2026-12-09.** Re-evaluated the same way as Phase 2,
with experiments on the real CLI first. Implemented, each test-first: the page list is loaded
inside the translation boundary (bug 6: a broken page list crashed the whole run) and 0-page PDFs
fail with "no pages found" (LLD D-3; they used to pass silently as "0 pages"); the extension is
matched in any case (`.PDF` was skipped silently); `pypdf[crypto]` (LLD D-5; AES-256 crashed the
run and AES-128 was stored as empty pages blamed on OCR, both reproduced before the fix); failed
pages are reported under their own heading. The golden test is unchanged.
Deferred: the "1 page" wording (it would force regenerating the golden snapshot for a cosmetic
change; do it when the snapshot changes for a real reason); a full ordered translation table with
`UNSUPPORTED` and `MISSING_DEPENDENCY` reasons (trigger: a real PDF raises a library error we don't
translate). Not done: reporting a file deleted mid-run as "cannot read file" (rare; `detail`
already shows the cause).

## 11. Architectural decisions and known limitations

These IDs belong to this LLD. `ARCHITECTURE.md` has its own decisions numbered D1–D8 (for example,
ARCHITECTURE D3 is SHA-256 identity), so always write "LLD D-3" or "ARCHITECTURE D3" when
referring to one.

Already in force and unchanged by this design: the decisions in `ARCHITECTURE.md` (page as the unit
of citation, two page numbers, SHA-256 identity, keeping empty pages, deterministic normalization,
JSONL rebuilt each run, failure isolation, pypdf). The duplicate check before parsing was
implemented and approved on 2026-12-09.

- **LLD D-1, restructure into these components in three phases.** Approved 2026-12-09. All three
  phases implemented and approved 2026-12-09; Phases 2 and 3 reduced in scope (§10).
- **LLD D-2, hash each file once, through `SourceFile`.** Confirmed 2026-12-09; implemented in
  Phase 1. It replaces the earlier approved choice of hashing twice so a caller could never pass a
  wrong `doc_id`: `SourceFile` keeps that guarantee by only being created from the file's bytes.
  Python cannot make a constructor private, so a test checks no code calls it directly.
- **LLD D-3, a PDF with no pages fails** ("no pages found") instead of being ingested with a
  warning, because it contributes nothing and accepting it silently hides that. Confirmed;
  implemented in Phase 3.
- **LLD D-4, keep existing output when nothing is readable** (exit 1) rather than clearing it.
  Losing yesterday's good output because today's folder was wrong is worse than output that doesn't
  match the folder. Confirmed; current behaviour, preserved by Phase 2 (tested).
- **LLD D-5, add `cryptography` through `pypdf[crypto]`**, because AES-encrypted PDFs are common and
  otherwise crash the run or come out empty. Approved; implemented in Phase 3. `cryptography` has
  no upper version bound (pypdf requires only `>=3.1`); it doesn't affect unencrypted text.
- **LLD D-6, accept that the two output files are not replaced as one transaction** (§8). Each
  `os.replace` is atomic; the pair is not. A failure or crash between them leaves a new
  `pages.jsonl` with the old `documents.jsonl`, and the first replacement cannot be rolled back.
  Accepted because the output is rebuilt by re-running ingest; a test reproduces the state;
  Feature 2's `load_corpus` refuses files that disagree. Approved; implemented in Phase 2
  (reworded 2026-12-09: no longer refers to `fsync`).
- **LLD D-7, lock the output folder for the duration of a run** so concurrent runs can't corrupt
  each other. Unique temp names alone were rejected because the two runs' final swaps could still
  interleave. Approved 2026-12-09; **deferred** 2026-12-09: ingest is run by hand, one run at a
  time. Trigger: ingest is automated (schedule, file watcher) or can run concurrently.
- **LLD D-8, exit code 3 when a run aborts unexpectedly**, so scripts can tell "your folder had
  nothing usable" (1) from "the tool failed" (3). Approved 2026-12-09; **deferred** 2026-12-09: no
  script reads the exit code, and the traceback already explains the failure. Trigger: a script or
  CI step needs to tell the two apart.
- **LLD D-9, `fsync` the output files and folder**, so the result survives a power cut. Approved
  2026-12-09; **withdrawn** 2026-12-09: the output can always be rebuilt from the PDFs.
- **LLD D-10, accept that a file edited between hashing and parsing is not detected.** Detecting it
  costs a second read of every file for a very rare case. Confirmed 2026-12-09.

- **LLD D-11, the output folder and its hidden lock file are left in place even when nothing is
  published.** The lock (LLD D-7) and the temp files need the folder at the start of a run, so an
  empty input folder now leaves an empty output folder (plus `.ingest.lock`) instead of none.
  Removing a folder the run created was rejected: deleting the lock file while another run may be
  opening it reintroduces the race the lock exists to prevent. The existing test changes from "no
  output folder" to "no JSONL files written". Approved 2026-12-09; **withdrawn** 2026-12-09
  together with the lock (D-7): the folder is still created only when something is published, so
  an empty input folder creates no output folder and the existing test is unchanged.
- **LLD D-12, a run refused because another run holds the lock exits with code 3**, like any other
  run-level failure: nothing was written and the tool, not the input, is the problem. Approved
  2026-12-09; **deferred** with D-7 and D-8.

**Open question**

- *A `--verbose` switch* that re-enables pypdf's warnings for debugging. Not needed yet; revisit when
  real PDFs produce failures that the `detail` text doesn't explain.

**Known limitations** that remain after all three phases: no OCR; reading order follows the order
the PDF draws text; tables are flattened and headings aren't detected; headers, footers and
mid-sentence line breaks stay in the text; near-duplicates aren't detected; printed labels may
disagree with the document's own table of contents; only the top level of the folder is scanned;
the two output files are not replaced as one transaction (LLD D-6); memory grows with the pile's
total text; a power cut can lose the newest output; nothing stops two runs writing the same output
folder; an unexpected abort exits with 1, like "no readable PDFs"; a library error we haven't seen
yet can still crash the run (loudly, with a traceback); an encrypted PDF that also has a broken page
list is reported as "encrypted with a password"; the report says "1 pages".
