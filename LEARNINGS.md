# Learnings

Concepts learned while building this project, in the order we met them.

## Feature 1: PDF → pages

### A PDF is drawing instructions, not text
A Word file stores "here is a paragraph". A PDF stores instructions like
"use font F1, draw `Sol` at (72, 700), draw `ar panels` at (94, 700)". There are no
words, paragraphs or reading order, only glyphs at coordinates. **Text extraction
reconstructs text from glyph positions**, which is why it fails in predictable ways:

| Problem | Example | Effect on us |
|---|---|---|
| Multi-column layout | Columns interleaved line by line | Garbled sentences, worse search |
| Headers/footers | "Annual Report 2024" on every page | Noise in search results |
| Ligatures | "ﬁ" is one character | "file" doesn't match "ﬁle" (fixed by NFKC) |
| Hyphenation | "inter-\nnational" | Word split in two |
| Scanned pages | Page is a photo | No text at all → needs OCR |

**Lesson:** the quality ceiling of an AI system over documents is set at ingestion.
The model can't cite or reason about text we failed to extract.

### Unicode normalization (NFKC)
The same visible text can be different bytes: "ﬁ" vs "fi", a non-breaking space vs a
space, full-width "Ａ" vs "A". NFKC maps these "compatibility" characters to their
plain forms, so text that looks the same compares equal. Matters for search
(Feature 3) and for verifying quotes (Feature 5).

### Content-addressed identity
Identify a document by a hash of its bytes (SHA-256), not by its name. Same content →
same id, regardless of file name. Changed content → new id. Git uses this same idea for
every file and commit.

### Physical page vs printed page label
Page 45 of the file can be printed as "37" (front matter numbered i, ii, iii…). PDFs
can contain a page-label table that maps one to the other. A citation a human can
check needs the printed label; our internal identity uses the physical number.

### Determinism at the data layer
Sorted inputs, content hashes, fixed normalization rules, sorted JSON keys → running
ingestion twice gives byte-identical output (there's a test for it). This is the
foundation for the "no guessing" design: if the data layer isn't reproducible,
nothing above it can be.

### Exception translation at a module boundary
A module wrapping a library catches that library's exceptions and raises its own
(`PdfExtractionError`). Callers then depend on one type, not five, and swapping the
library doesn't touch them. Errors are part of a module's interface, like return types.
`raise New(...) from e` keeps the original exception as `__cause__`, so the traceback
still shows the root cause.

### Specific vs broad `except`
Catch specific exceptions when the handler makes a claim about what went wrong; a broad
catch would turn a bug in our code (e.g. a typo → `AttributeError`) into a false
diagnosis ("not a readable PDF"). Catch broadly only when the failure is contained,
no claim is made, and the causes can't be listed (one malformed page). Cost: a real
bug there looks like an empty page.

### Moving code can move the failure point
Hashing before parsing made `file_sha256` the first code to open each file, so an
`OSError` that `_open_reader` used to translate would now crash the run. When you
reorder steps, check which step now meets each failure first.

### Testing "something did NOT happen": monkeypatch, then fakes
To prove a duplicate is never extracted, we first wrapped the extract function with a call
counter via `monkeypatch`. Patch the name where it is *looked up*: `from x import f` copies
the name into the importing module, so you patch it there, not in `x`.
Write the test first and watch it fail on the old code: that proves it detects the bug.
After the Phase 1 restructure the same test needs no patching: a `FakeBackend` records
every path it was asked to open (`backend.opened`), and the test checks the duplicate
isn't in it. `monkeypatch` is still the tool for reaching *inside* a real library
(e.g. making pypdf's `extract_text` raise on page 2).

### Dependency injection and the composition root
A class receives its collaborators (`IngestPipeline(extractor, sink)`) instead of
creating them. Only `main()` decides which concrete classes are used: it is the
*composition root*. Benefits: tests pass fakes (no PDFs, no disk); a second backend or
store is a new class, not an edit. `Protocol` makes this cheap in Python: any object with
the right methods fits, no inheritance needed (structural typing). Cost: one more
indirection to follow when reading.

### Fakes vs mocks
A *fake* is a small working implementation (`ListSink` keeps pages in a list). A *mock*
records calls and asserts on them. Fakes test behaviour ("what ended up stored"); mocks
test interaction ("was `add` called 3 times") and break when the implementation is
refactored. Prefer fakes at boundaries you own.

### Golden (characterization) tests before a refactor
Before restructuring, save the current output (`tests/golden/`) and assert the new code
produces the same bytes. A refactor that changes behaviour fails immediately. It pins
*everything*, including bugs, so intended behaviour changes must update the golden files
on purpose, in a separate step.

### Context managers as a unit of work
`with sink.document(doc) as writer:` commits the document only if the block finishes;
if it raises, nothing is kept. `@contextmanager` turns a generator into this: code before
`yield` is setup, code after it runs only on a clean exit (unless wrapped in
`try/finally`). Nested `with` blocks exit in reverse order: the inner one first.

### Generators and laziness
`pages()` yields one page at a time, so a caller can process a 300-page PDF without
holding all pages. A generator's resources must stay open while it is consumed, which is
why pages are read inside the `with extractor.open(...)` block. Laziness only helps
end-to-end: Phase 1's writer still buffers everything (Phase 2 streams to disk).

### Result objects instead of exceptions or booleans
`run()` returns `Ingested | Duplicate | Failed` per file. Each carries exactly the data
for its case, and `match` makes the caller handle each one. With more than two outcomes
this beats `bool` + side lists. Raising `TypeError` on an unknown type stops a new
outcome being silently dropped.

### State that outlives a call
`kept` (doc_ids seen so far) first lived on the pipeline object, so a second `run()`
reported files as duplicates of themselves. Per-call state belongs in the call (a local
variable), not on the object.

### Long documents and the context window
A 300-page PDF is ~800,000 characters ≈ 200,000 tokens (≈ 4 chars/token for English).
A pile of such documents is millions of tokens: too large, too costly and too noisy to
send to an LLM with every question. Extraction scales fine (page by page); the reason
chunking and retrieval (Features 2–3) exist is to pick the few relevant pages.
