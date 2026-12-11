# Architecture

## Goal
Ask questions about a pile of PDFs; get answers where every fact carries a source
(file, page, exact quote) that code has verified.

## Guiding principle: code decides, the LLM synthesizes
Everything that *can* be deterministic is code: reading PDFs, splitting text,
searching, verifying citations, caching. The LLM is used for one thing: writing an answer
from passages code gave it, or none if they don't answer the question (D13), in a structured
format code can check. Unverifiable output is rejected, not shown.

## Pipeline (target)
```
PDFs ─► [1 extract pages] ─► [2 chunk] ─► [3 search index]
                                                │
question ─────────────────────────────► [3 retrieve top passages]
                                                │
                                   [anything found? ── no ─► "no passage shares a search term"]
                                                │ yes
                                   [4 LLM: claims + quotes, or no claims (6)]
                                                │
                                   [5 verify: every quote on its page] ─► answer + sources
```
Numbers are feature numbers (see TODO.md). Built so far: **1 to 8**. Feature 7 (evaluation) is not a
step in the pipeline: it runs the pipeline on questions with known answers and scores it.

## Modules
The package has one folder per pipeline step, and `tests/` mirrors it: `common/` (shared types and text
normalization), `ingestion/`, `storage/`, `retrieval/`, `answering/`. `evaluation/` measures the others, and none of them imports it.

Feature 1's modules, their responsibilities and the reasoning behind them are described in
its low-level design: [docs/lld/feature-1-pdf-to-pages.md](docs/lld/feature-1-pdf-to-pages.md)
(§3–§4), with implementation detail in [LLD_TECHNICAL_NOTES.md](docs/lld/LLD_TECHNICAL_NOTES.md).
In short: `ingest.py` runs the pipeline and the CLI; `source_files.py`, `extractor.py`,
`pypdf_backend.py` (the only module importing pypdf) and `corpus_writer.py` do one step each;
`models.py`, `errors.py` and `text_normalization.py` depend on nothing, so every later module
(search, LLM client) can use them without pulling in pypdf.

Feature 2 ([design](docs/lld/feature-2-chunking.md)): `corpus.py` loads ingest's output and
refuses it if the two files disagree; `chunking.py` cuts pages into chunks (pure functions, nothing
stored) and has a command to inspect them. Neither imports pypdf.

Feature 3 ([design](docs/lld/feature-3-bm25.md)): `tokenization.py` turns text into search terms, for
chunks and questions alike; `search.py` ranks chunks for a question with BM25 and has a command to
try it.

Feature 4 ([design](docs/lld/feature-4-answers.md)): `llm.py` says what the rest of the code knows about a
model; `openai_client.py` (the only module importing openai) sends one request and returns JSON;
`question_answering.py` builds the prompt and turns the reply into claims with sources; `ask.py` is the
command that connects loading, chunking, search and the model.

Feature 5 ([design](docs/lld/feature-5-verification.md)): `verification.py` looks up each quote in the cited
chunk and sorts the claims into verified and rejected. No model, no I/O.

Feature 8 ([design](docs/lld/feature-8-search.md)) changed one setting: the model is sent the top 8 chunks instead of 5.
Embeddings were measured and deferred, so search is still BM25 only.

Feature 7 ([design](docs/lld/feature-7-evaluation.md)): `dataset.py` loads questions with known sources and refuses them if
they don't fit the PDFs; `retrieval.py` scores search; `answers.py` asks the model every question and saves the
replies; `report.py` collects a person's grades and prints the scores.

## Decisions
These are project-wide decisions, numbered D1–D14. Feature LLDs number their own decisions
with a hyphen (LLD D-1 … for Feature 1, F2-1 … for Feature 2, F3-1 … for Feature 3, F4-1 … for Feature 4, F5-1 … for Feature 5, F6-1 … for Feature 6, F7-1 … for Feature 7); write "ARCHITECTURE D3" or "LLD D-3" to avoid confusing them.

### D1. Page is the unit of citation (Feature 1)
The brief requires "document and page". Page boundaries exist only at extraction
time; if lost there, no later step can recover them. So every piece of text carries
its page from the start.

### D2. Two page numbers: `page_number` and `page_label`
`page_number` = physical position (1-based), always present, used for identity.
`page_label` = number printed on the page ("iv", "37"), read from the PDF's
page-label table, falling back to the physical number. Citations will show both,
because humans look for the printed number.

### D3. `doc_id` = SHA-256 of file bytes
Content-addressed identity: renaming doesn't change it, editing does, duplicates
are detectable. Deterministic. Cost: hashing reads the whole file (fast; ms per MB).
`ingest.py` hashes each file *before* parsing, so a duplicate costs one hash instead of
a full extraction. *(Superseded by LLD D-2, 2026-12-09: the file was first hashed twice so a
caller could never pass in a wrong `doc_id`; it is now hashed once through
`SourceFile.from_path`, which keeps that guarantee.)*

### D4. Keep empty pages
A page with no extractable text is stored with `text == ""` and reported, not dropped:
numbering stays complete and scanned pages are visible instead of silently missing.

### D5. Deterministic normalization
NFKC Unicode normalization + whitespace cleanup. Same bytes in → same text out.
No de-hyphenation or header/footer removal yet (heuristics; revisit if they hurt search).

### D6. JSON Lines storage, full rebuild each run
`data/documents.jsonl`, `data/pages.jsonl`: inspectable with `head`/`grep`, diffable,
keys sorted so identical input gives byte-identical output. Each ingest rebuilds from
scratch: simple and leaves no stale state. Revisit (SQLite, incremental) when the
pile gets large.

Both files are published through temp files and `os.replace`, so a failed run never
damages the previous output. The two replacements are not one transaction: a crash
between them pairs new pages with old documents (LLD D-6). Accepted because the output
is rebuilt from the PDFs; `corpus.load_corpus` (Feature 2) checks that the files agree before anything uses them.

### D7. Failures are isolated
A bad file is reported and skipped; a bad page becomes an empty page. One corrupt
PDF must not stop the other 49.

Errors cross module boundaries as our own types: `pypdf_backend.py` translates pypdf's
exceptions into `PdfExtractionError` (`raise ... from e` keeps the original for debugging),
so pypdf's error types never leak out. Specific exceptions are caught where the handler
states a diagnosis ("not a readable PDF"); a broad `except Exception` is used only per
page, where no diagnosis is claimed and the failure modes can't be listed.

pypdf parses lazily, so an error surfaces where the code first touches the damaged part,
not where the file is opened. The backend loads the page list inside its translation
boundary for that reason (a broken page list used to crash the whole run). A crashed
page is reported as "failed to extract", never as blank or scanned.

### D8. pypdf as the PDF library
Pure Python, permissive (BSD) license. Rejected for now: PyMuPDF (AGPL license),
pdfplumber (slower, tables not needed yet), docling/unstructured (heavy ML layout
models). OCR (Tesseract) only if real PDFs turn out to be scans. Installed as
`pypdf[crypto]`, which adds `cryptography` for AES-encrypted PDFs. Swapping libraries
means writing a new `PdfBackend`; only `pypdf_backend.py` and the wiring in `main` change.

### D9. A chunk is an exact slice of one page (Feature 2)
`chunk.text == page.text[start:end]`, never across pages. Citations stay exact, and quotes are
verified against one version of the text instead of a cleaned-up copy. Chunks are computed in
memory from the pages; the chunker only chooses where to cut, it never writes text. Cost: a fact
across a page break is split.

### D10. Search is one replaceable method (Feature 3)
The rest of the system uses only `search(question, top_k) -> list[SearchHit]`. The question is raw
text, the results are our own types, and `[]` means "nothing matched": a failed search must raise, or
an outage would look like "not in your documents". Today `BM25Index` implements it in memory;
Elasticsearch or OpenSearch could later. No `Protocol` until there is a second implementation.

### D11. The model returns numbers and quotes; code supplies the sources (Feature 4)
The model sees numbered passages and returns claims, each with a passage number and a quote. Code turns the
number into a file and page, so a citation can't name a source that doesn't exist. All model calls go
through `LlmClient.complete_json`, so the provider can be swapped. A failed call raises `LlmError`; only a
valid, empty list of claims means "the passages don't answer this". `LlmClient` is a `Protocol`, unlike
search (D10), because it already has two implementations: OpenAI and the fake model in the tests.

### D12. Only verified claims are shown, with the page's own words (Feature 5)
A claim is shown only if its quote is in the cited chunk exactly once; only spacing may differ. Since 2026-12-12 a
quote may also be made of up to 3 parts of at least 3 words, each there exactly once and in the page's order; then all
the lines between them are shown too ([F5-7](docs/lld/feature-5-verification.md)). If a quote is nowhere on the page,
its first letter may be a capital where the page's word is all lowercase (F5-8). What is shown
is the page's text, not the model's copy. Removed claims are counted, never silently dropped, and "every quote
failed" is reported differently from "no answer". This proves that the words are on the page, not that they
support the claim, and the label says so.

### D13. No coverage gate: the model decides whether the passages answer the question (Feature 6)
A gate on missing words or low scores refused between 6 and 19 of 31 answerable questions, depending on the rule:
code can't tell a synonym ("broken" for "damaged") from a missing topic ("price"). Code refuses only when search
finds nothing. The model returns no claims if the passages don't answer, which live tests check (60 of 60). It never
claims that something is absent, because it has only seen what search found. Numbers and reasons:
[design](docs/lld/feature-6-coverage.md).

### D14. Quality is measured from saved replies, and a person judges meaning (Feature 7)
Code scores what has an exact answer: ranks, quotes, pages, cost. A person decides whether a quote supports its claim and
whether an answer is complete. Replies are saved with everything that influenced them, so scoring is free and
repeatable although the model isn't. Each problem gets a cause (retrieval, generation or verification), which says
what to improve next. Real datasets stay outside this public repository. First results:
[design](docs/lld/feature-7-evaluation.md).
