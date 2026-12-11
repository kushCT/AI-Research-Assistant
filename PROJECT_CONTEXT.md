# AI Research Assistant — Project Context

> **Purpose:** This document is the shared source of truth for the project. It helps Claude Code and ChatGPT continue work across conversations without losing technical decisions, implementation status, or learning progress.
>
> **Source-of-truth rule:** `TODO.md` is authoritative for the roadmap and outstanding work. If this file conflicts with `TODO.md`, `TODO.md` wins and this file must be updated.
>
> **Last updated:** 2026-12-11
> **Current milestone:** Next improvement not chosen yet (see §11 Immediate next action)
> **Project status:** Feature 1 Phases 1 (class-based restructure), 2 (safe publishing) and 3 (robustness) implemented, 2 and 3 in reduced scope; **Feature 1 approved 2026-12-09**. **Feature 2 (chunking) approved 2026-12-09** and merged into `main`. **Feature 3 (BM25) approved 2026-12-10** and merged into `main`. **Feature 4 (answers) approved 2026-12-10** and merged into `main`. **Feature 5 (answer verification) approved 2026-12-10** and merged into `main`. **Feature 6 (coverage) approved 2026-12-10** and merged into `main`: the planned gate was measured and rejected. **Feature 7 (evaluation) approved 2026-12-11** and merged into `main`. **Feature 8 (better search) approved 2026-12-11** and merged into `main`: 8 passages instead of 5; embeddings measured and deferred. **Feature 5 follow-up (quotes in parts) approved 2026-12-12** and merged into `main`. Public repo: https://github.com/kushCT/AI-Research-Assistant (first push 2026-12-09, CI on GitHub Actions).

---

## 1. Project Vision

Build a Research Assistant that answers questions about a collection of PDF documents in plain English, with a verifiable source for every fact: **document + page + exact quote**.

The goal is not just to build a working RAG application. The goal is to understand how AI-powered backend systems work internally, including:

- Document ingestion and processing
- Text extraction and chunking
- Keyword, semantic, and hybrid retrieval
- LLM integration and answer generation
- Code-side verification of LLM output
- Citation and source attribution
- Evaluation of retrieval and answer quality
- Performance, latency, cost, and scalability

**Learning objective:** Become capable of independently designing, implementing, debugging, and explaining an AI application backend.

Do not optimize for finishing quickly at the expense of understanding.

## 2. Development Philosophy — Mentor Mode

This is a learning-oriented project. The AI assistant must behave like a patient senior engineer mentoring a developer, not an autonomous coding agent.

### Required workflow

For every feature:

1. **Understand:** Explain the problem and why the feature is needed.
2. **Explore:** Inspect the existing code and identify relevant components.
3. **Design:** Discuss possible approaches, trade-offs, and alternatives.
4. **Experiment:** Use small examples or exercises to understand the underlying concept.
5. **Implement:** Make one small, logically complete change at a time.
6. **Test:** Explain what the tests verify and why.
7. **Review:** Examine the implementation, edge cases, and design decisions.
8. **Approve:** Wait for explicit user approval before moving to the next feature.

### Rules

- Do not implement multiple features in one go.
- Do not make large changes without explaining the reasoning.
- Do not modify files without explicit approval.
- Do not rewrite working code merely because another approach exists.
- Explain unfamiliar concepts before using them.
- Ask questions to check understanding.
- Give small exercises where useful.
- Explain trade-offs instead of presenting one approach as universally correct.
- Preserve existing architecture unless a change is discussed and approved.
- Never mark a feature complete simply because the code has been generated.
- The user must understand and approve the implementation.

## 3. Project Technology

The project currently uses:

- Python ≥ 3.11 (local environment: 3.13.5 in `.venv/`), package `research_assistant/`
- pypdf for PDF extraction, installed as `pypdf[crypto]` (adds `cryptography` for AES-encrypted PDFs)
- pytest for testing; fpdf2 (test-only) to generate PDFs inside tests
- JSONL for storing extracted document and page records
- **LLM provider: OpenAI** (`openai` package, model `gpt-6-luna`). All model calls live in `answering/openai_client.py` so the provider can be swapped. The key comes from `OPENAI_API_KEY`.

Other choices, such as embedding models and storage for search indexes, should be evaluated when their corresponding features are reached.

Do not introduce dependencies prematurely.

## 4. Current Architecture

### Existing project structure

```text
AI-Research-assistant/
│
├── research_assistant/
│   ├── common/
│   │   ├── models.py              # Document, Page, Chunk (frozen dataclasses, no logic)
│   │   └── text_normalization.py  # normalize_text
│   ├── ingestion/
│   │   ├── ingest.py              # IngestPipeline, outcomes, IngestSummary, report, CLI (composition root)
│   │   ├── source_files.py        # find_pdfs, file_sha256, SourceFile (hashed once)
│   │   ├── extractor.py           # PdfBackend/OpenPdf Protocols, PageExtractor, ExtractedDocument
│   │   ├── pypdf_backend.py       # PypdfBackend: the only module importing pypdf
│   │   └── errors.py              # FailureReason, PdfExtractionError, describe_failure
│   ├── storage/
│   │   ├── corpus_writer.py       # CorpusSink Protocol, JsonlCorpusWriter
│   │   └── corpus.py              # load_corpus: reads both JSONL files, refuses them if they disagree
│   ├── retrieval/
│   │   ├── chunking.py            # chunk_page, chunk_corpus (exact page slices), inspect CLI
│   │   ├── tokenization.py        # tokenize: text -> search terms (chunks and questions)
│   │   └── search.py              # SearchHit, BM25Index (search, explain; top 8 by default), search CLI
│   ├── answering/
│   │   ├── llm.py                 # LlmClient Protocol, Completion, LlmError
│   │   ├── openai_client.py       # OpenAIClient, build_request: the only module importing openai
│   │   ├── question_answering.py  # build_prompt, answer_question, Claim, Answer
│   │   ├── verification.py        # verify_answer: is each quote in the cited passage?
│   │   └── ask.py                 # ask CLI (--show-prompt prints the request without sending it)
│   └── evaluation/                # measures the app; the app never imports it
│       ├── dataset.py             # load_dataset: questions with known sources, refused if they don't fit the PDFs
│       ├── retrieval.py           # Recall@K, recall within N words, MRR; compares settings (free)
│       ├── answers.py             # asks every question and saves the replies (estimate only without --send)
│       └── report.py              # a person's grades, scores, cause of each problem (free)
│
├── tests/                     # 359 tests + 43 paid (-m live), same folders; support.py (fakes), golden/ (snapshot)
├── docs/lld/                  # Feature 1 LLD + technical notes, designs of Features 2 to 8
├── .github/workflows/tests.yml  # CI: pytest on Ubuntu 3.11–3.13 and macOS 3.13
├── pdfs/                      # input PDFs (synthetic dataset, see §6)
├── data/                      # generated output, git-ignored
├── pyproject.toml, README.md, LICENSE (MIT)
└── CLAUDE.md, ARCHITECTURE.md, LEARNINGS.md, API.md, TODO.md, PROJECT_CONTEXT.md
```

The project is a git repository (branch `main`, remote `origin` on GitHub, public).
Inspect the actual repository before assuming the structure has not changed.

### Current data flow

```text
pdfs/*.pdf  (top level, .pdf in any case, sorted by file name)
   |
   v
find_pdfs() -> SourceFile.from_path()     source_files.py  (SHA-256 doc_id, once)
   |                                       duplicate? -> Duplicate outcome, never parsed
   v
PageExtractor(PypdfBackend).open()        extractor.py / pypdf_backend.py
   labels -> pages() generator -> extract_text() -> normalize_text()
   |
   v
IngestPipeline.run() -> Ingested | Duplicate | Failed   ingest.py
   |                     pages -> CorpusSink.document() (commit only if no exception)
   v
JsonlCorpusWriter -> data/documents.jsonl, data/pages.jsonl   (at end: .tmp files, then os.replace)
IngestSummary -> console report

load_corpus(data/) -> Corpus(documents, pages)   corpus.py  (CorpusError if the files disagree)
   |
   v
chunk_corpus(pages) -> list[Chunk]               chunking.py (in memory, never stored;
   chunk.text == page.text[start:end])            inspect: python -m research_assistant.retrieval.chunking data/
   |
   v
BM25Index(chunks).search(question) -> list[SearchHit(chunk, score)]   search.py (in memory;
   tokenize() for chunks and question                                 python -m research_assistant.retrieval.search data/ "question")
   |
   v
answer_question(question, chunks, OpenAIClient()) -> Answer(claims, tokens)   question_answering.py
   build_prompt -> build_request -> OpenAI -> Claim(text, quote, chunk)       python -m research_assistant.answering.ask data/ "question"
   |
   v
verify_answer(answer) -> VerifiedAnswer(claims, rejected)   verification.py (no model; only verified claims are shown)
```

### Target pipeline

```text
PDFs -> [1 extract pages] -> [2 chunk] -> [3 search index]
question -> [3 retrieve] -> [4 LLM: claims + quotes, or no claims (6)] -> [5 verify quotes] -> answer + sources
```

Numbers are feature numbers from `TODO.md`. Built so far: **1 to 8** (7 measures the pipeline; it is not a step in it).

## 5. Implemented Feature — Feature 1: PDF → pages

**Status:** Phases 1, 2 and 3 implemented; **Feature 1 approved 2026-12-09.**
**50 tests passing.** Design: `docs/lld/feature-1-pdf-to-pages.md` (decisions LLD D-1…D-12);
signatures: `API.md`.

### `models.py`

Two frozen dataclasses, no logic:

**Document** — `doc_id` (SHA-256 of the PDF bytes), `file_name`, `num_pages` (physical count).

**Page** — `doc_id`, `file_name` (every page carries its source), `page_number` (physical,
1-based, identity), `page_label` (printed label from the PDF's label table; falls back to
`str(page_number)`), `text` (normalized; `""` if no text layer or extraction failed; empty
pages are kept).

### Modules

- `errors.py`: `FailureReason` (`UNREADABLE_FILE`, `NOT_A_PDF`, `PASSWORD`, `NO_PAGES`) and
  `PdfExtractionError(reason, file_name, detail)`.
- `text_normalization.py`: `normalize_text` — NFKC, remove NUL, collapse spaces/tabs, trim
  line ends, at most one blank line, strip.
- `source_files.py`: `find_pdfs` (any-case `.pdf`, sorted by exact name), `file_sha256` (64 KiB blocks), `SourceFile` created only via
  `from_path`, so its `doc_id` always comes from the file's bytes (LLD D-2; a test enforces it).
- `extractor.py`: `PdfBackend` / `OpenPdf` Protocols; `PageExtractor` turns `RawPage`s into
  normalized `Page`s lazily, keeping per-page errors.
- `pypdf_backend.py`: opens PDFs (empty-password RC4/AES OK), translates pypdf errors,
  loads the page list inside the translation boundary (`_count_pages`: broken → `NOT_A_PDF`,
  0 → `NO_PAGES`), reads page labels (malformed table → `1, 2, 3…`), catches per-page failures.
- `corpus_writer.py`: `JsonlCorpusWriter` — per-document unit of work (pending pages kept in
  memory, discarded on failure); publishes sorted-key JSONL only on a clean exit with at least
  one document, via hidden `.tmp` files and `os.replace`, so a failed write keeps the old
  output (byte-identical output for identical input).
- `ingest.py`: `IngestPipeline(extractor, sink)` yields `Ingested | Duplicate | Failed` per file;
  duplicates detected by `doc_id` before parsing (first by file name is kept); `IngestSummary`
  and `format_report` (empty and failed pages under separate headings); `main()` wires the
  concrete classes.
- CLI: `python -m research_assistant.ingestion.ingest <folder> [--out data]`. Exit codes: 0 written,
  1 no readable PDFs (nothing written), 2 folder not found. An unexpected crash prints a
  traceback and also exits 1 (exit code 3 deferred, LLD D-8).

### Testing

Tests generate their own PDFs (`make_pdf`, `encrypt_pdf`) in `tmp_path`. `tests/support.py`
has fakes (`FakeBackend`, `ListSink`) so pipeline tests need no PDFs or disk. A golden test
compares output and report byte-for-byte with `tests/golden/`. Coverage: normalization, page
numbering and labels, empty and failed pages, hashing, corrupt/encrypted/unreadable files,
ordering, duplicates (never extracted; per-run state), unit-of-work rollback, report, CLI,
safe publishing (old output survives a failed write; no temp files left; a test pins the
two-file limitation), broken page lists and 0-page PDFs (`corrupt_pdf` helper), AES-128/256,
any-case `.pdf`, failed vs empty pages in the report.

Verified: **50 passed** (2026-12-09), also with `-X dev -W error`; CI runs on every push.

## 5b. Implemented Feature — Feature 2: pages → chunks

**Status:** Approved 2026-12-09. Design:
`docs/lld/feature-2-chunking.md` (decisions F2-1…F2-5); signatures: `API.md`. 42 tests.

- **Rule (F2-1, ARCHITECTURE D9):** a chunk is an exact slice of one page,
  `chunk.text == page.text[start:end]`; never across pages.
- **`chunk_page`:** words found with their positions; each line is a unit (lines longer than
  `max_words` are cut into word pieces); units packed into chunks of at most `max_words=250`
  words **including** `overlap_lines=1` of overlap; overlap dropped when it doesn't fit.
- **`chunk_id`** = `doc_id:page_number:start-end` (F2-3; `end` included so the id names the text).
- **Not stored** (F2-4): recomputed from pages in milliseconds.
- **`load_corpus`** (F2-5): refuses missing, malformed or disagreeing files; closes the LLD D-6 gap
  at the reader. Splits records on `"\n"` only (U+2028 can appear raw in the text).
- **On `pdfs/`:** 13 chunks from 12 pages. Seen: chunk 2 of `01` p.1 lost its heading
  "4. Cleaning and maintenance" (headings deferred, TODO).

## 5c. Implemented Feature — Feature 3: keyword retrieval (BM25)

**Status:** Approved 2026-12-10. Design:
`docs/lld/feature-3-bm25.md` (decisions F3-1…F3-8); signatures: `API.md`. 99 tests.

- **`tokenize`** (F3-1): one function for chunks and questions. Contractions are expanded first, so
  negation survives; possessives and a short English stopword list are dropped; `12.4` stays whole.
- **`BM25Index`** (F3-2…F3-4): our own BM25 over an in-memory inverted index, fixed once built;
  `k1=1.5`, `b=0.75`.
- **`search(question, top_k=5)`** (F3-5): only chunks sharing a term; `[]` if none. Overlapping
  neighbours are kept (F3-6).
- **Replaceable engine** (F3-8, ARCHITECTURE D10): callers use only `search()`; `explain()` is BM25-only.
- **On `pdfs/`:** 18 of 19 sample questions rank the answer first, the other second. The questions were
  written after reading the PDFs, so this is a regression check, not a quality measure.

## 5d. Implemented Feature — Feature 4: answer generation

**Status:** Approved 2026-12-10. Design:
`docs/lld/feature-4-answers.md` (decisions F4-1…F4-8); signatures: `API.md`. 53 tests + 24 paid.

- **Prompt:** instructions, the top 5 chunks as numbered passages (no neighbours, F4-6), the question.
- **Reply:** claims with a quote and a passage number; code turns the number into file and page (F4-2, F4-3).
- **Failures raise `LlmError`** (F4-4). No search hits: no call (F4-5).
- **`gpt-6-luna`** (F4-1), chosen over a local 7B model and `gpt-6.1-terra` on 24 questions.
- **Quotes are not checked here**; Feature 5 does that.
- **Live run on `pdfs/`:** 24 of 24 passed, about $0.0025. A regression check, not a quality measure.

## 5e. Implemented Feature — Feature 5: answer verification

**Status:** Approved 2026-12-10. Design:
`docs/lld/feature-5-verification.md` (decisions F5-1…F5-6); signatures: `API.md`. 39 new tests.

- **Rule (F5-1…F5-3):** the quote must be in the cited passage exactly once. Only spacing may differ; words and
  numbers can't be cut.
- **Shown (F5-4):** the page's whole lines, not the model's copy.
- **Failed claims (F5-5):** removed and counted; the others stay. All failed is reported differently from no answer.
- **Limit:** a real quote doesn't prove that it supports the claim; the label says so (F5-6).
- **Measured:** all 43 saved OpenAI quotes are verified; live run 24 of 24 passed.
- **Follow-up 2026-12-12 (F5-7):** a quote may be made of up to 3 parts of at least 3 words, each there exactly once and in
  page order; all lines between them are shown. Two true claims in the saved evaluation runs are now shown; 28 unchanged.
- **Follow-up 2026-12-12 (F5-8):** if a quote is nowhere on the page, its first letter may be a capital where the page's
  word is all lowercase; it must still be there exactly once. One claim came back; 133 of 134 unchanged.

## 5f. Implemented Feature — Feature 6: coverage (no gate)

**Status:** Approved 2026-12-10. Design: `docs/lld/feature-6-coverage.md` (decisions F6-1…F6-4).

- **The gate was rejected (F6-1):** rules on missing words or scores refused 6 to 19 of 31 answerable questions. Code
  can't tell a synonym ("broken") from a missing topic ("price").
- **The model decides (F6-3):** no claim in 60 of 60 tries at 12 unanswerable questions.
- **Absence is never a claim (F6-4):** one sentence added to the prompt. False "the document does not specify" claims
  went from 2 in 10 to 0 in 30.
- **Found for Feature 8:** search misses the answer to 2 of 12 reworded questions.

## 5g. Implemented Feature — Feature 7: evaluation

**Status:** Approved 2026-12-11. Design: `docs/lld/feature-7-evaluation.md`
(decisions F7-1…F7-6); signatures and dataset format: `API.md`. 64 tests.

- **Dataset:** 4 real product PDFs (29 pages), 12 answerable and 3 unanswerable questions. It and its runs are kept outside the
  public repo.
- **Who decides (F7-1):** code scores ranks, quotes, pages and cost; a person judges support and completeness.
- **Saved replies (F7-2):** scoring is free and repeatable.
- **Search baseline:** Recall@5 0.61, MRR 0.84, every source in the top 5 for 4 of 12 questions.
- **Answer baseline (one run, graded by the user):** 2 of 12 correct and complete; 3 of 3 unanswerable ones without a claim;
  11 of 12 shown claims supported, 1 false. Causes: retrieval in 8 questions, verification in 2, generation in 1.
- **Update 2026-12-12 (same replies, after F5-7 and F5-8):** 4 of 12 complete; verification causes 0.
- **No setting changed:** 12 questions are too few.

## 5h. Implemented Feature — Feature 8: better search

**Status:** Approved 2026-12-11. Design: `docs/lld/feature-8-search.md` (F8-1…F8-3).

- **Measured first:** word forms, two local and two OpenAI embedding models, and rank fusion (about $0.005 paid).
  No option clearly beat BM25; the best result (9 of 12 with every source in the top 8) didn't survive small changes.
- **Built (F8-1):** 8 passages instead of 5. Every source sent: 4 → 6 of 12. Graded run: still 2 of 12 complete,
  but problems caused by search fell from 8 to 5 and those caused by the model rose from 1 to 5.
- **Update 2026-12-12 (same replies, after F5-7 and F5-8):** 4 of 12 complete with 5 passages, 3 of 12 with 8. Not a
  reason to send fewer: the difference is on questions whose sources both runs sent (the model varied between days).
- **Deferred (F8-2):** embeddings and word forms, until a fixed comparison on 5 to 10 new questions.

## 6. Test PDF Dataset

A synthetic PDF dataset (generated with ReportLab, standard Helvetica fonts, A4) is stored in `pdfs/`.

| File | Purpose |
|---|---|
| `01_text_manual.pdf` | Selectable text, headings, and table |
| `02_two_column_paper.pdf` | Two-column academic-style document |
| `03_report_front_matter.pdf` | 9 pages; PDF page labels (`i–iii`, `1–6`) and table of contents |
| `04_scanned_image_only.pdf` | Image-only scanned page |
| `05_duplicate_manual_copy.pdf` | Byte-for-byte duplicate of `01` |

### Observations from the ingestion run (2026-12-08)

- Result: 4 documents, 12 pages; `05` skipped as duplicate of `01`; `04` page 1 reported as empty.
- `page_number` matched the "PDF page N" footers and macOS Spotlight page counts.
- `03` labels were read as `i, ii, iii, 1, 2, 3, 4, 5, 6`. **The label table disagrees with the document's own TOC by one page** (TOC: Foreword = `i`; label table: cover = `i`).
- `02` was extracted in correct column order, because the PDF draws the left column first. pypdf follows content-stream order, not visual layout.
- Footers are extracted at the top of the page text.
- The table in `01` is flattened to plain text.
- The "Implementation note" paragraph repeats verbatim on 5 pages of `03`.
- Line breaks are preserved mid-sentence.
- NFKC normalization changed nothing on any page; ligature handling is untested on real files.
- Rerunning ingestion produced byte-identical output.

## 7. Important Architecture Decisions

These decisions should not be changed silently. Full rationale: `ARCHITECTURE.md`.

### Decision 0: Determinism first

Code makes every decision it can: extraction, retrieval, gating, verification, caching. The LLM is used only for synthesis, and its output is verified by code before it is shown. No guessing.

### Decision 1: Preserve PDF page labels

The extractor reports page labels supplied by the PDF's page-label table.

It does not infer or correct labels using the table of contents.

If a validation layer is added, it annotates findings separately and never modifies `Page` data.

### Decision 2: Physical page number vs. page label

- `page_number`: Physical position of the page in the PDF. Always correct; used for identity.
- `page_label`: Human-readable label supplied by the PDF. A claim by the PDF, not a verified fact.

These values may differ.

### Decision 3: SHA-256 document identity

Use the SHA-256 hash of the original PDF bytes as `doc_id`.

A byte-level change results in a new document ID.

This supports exact duplicate detection and automatic cache invalidation when content changes.

### Decision 4: Empty extracted text is valid

An empty page is kept, not dropped, so page numbering stays complete.

It may represent:
- A blank page.
- An image-only scanned page.
- A page with content that pypdf cannot extract.

OCR is not currently implemented.

### Decision 5: Deterministic normalization

NFKC Unicode normalization and whitespace cleanup only. No de-hyphenation or header/footer removal.

### Decision 6: JSONL storage, full rebuild

Sorted keys, one record per line, rebuilt from scratch on each run. Published through temp
files and `os.replace`; the two files are not replaced as one transaction (LLD D-6).

### Decision 7: Failure isolation

A bad file is reported and skipped; a bad page becomes `""`.

### Decision 8: pypdf

Pure Python, BSD license. Swapping libraries means a new `PdfBackend` class next to `pypdf_backend.py`; nothing else changes.

Feature 1's own design decisions (restructure phases, hashing once, 0-page PDFs, the two-file gap; lock and exit code 3 deferred, `fsync` withdrawn, …) are LLD D-1…D-12 in `docs/lld/feature-1-pdf-to-pages.md`.

### Decision 9: The LLM never parses PDFs

`page.text` must come from code that cannot invent text. Otherwise quote verification would compare the LLM against its own transcription.

### Decision 10: A chunk is an exact slice of one page

Chunks only choose where to cut; page text stays the single source of truth for citations and quote verification (ARCHITECTURE D9). Boilerplate removal, if ever wanted, must not change `Page.text`.

### Decision 11: Search is one replaceable method

Only `search(question, top_k) -> list[SearchHit]` is used outside the search module, so Elasticsearch or OpenSearch can replace `BM25Index`. `[]` means "nothing matched"; a failure must raise (ARCHITECTURE D10).

### Decision 12: The model returns numbers and quotes; code supplies the sources

The model never writes a file name or page. All calls go through `LlmClient.complete_json`; a failed call raises and never looks like "no answer" (ARCHITECTURE D11).

### Decision 13: Only verified claims are shown, with the page's own words

Verification is code, never a similarity score. It proves that the words are on the page, not that they support the claim (ARCHITECTURE D12). A quote may be made of up to 3 parts of the page, each found exactly once (F5-7), and its first letter may be a capital where the page has lowercase (F5-8).

### Decision 14: No coverage gate

Code refuses only when search finds nothing. Whether the passages answer the question depends on meaning, so the model decides and live tests check it (ARCHITECTURE D13). This replaces the early idea of not calling the model when key terms are missing.

### Decision 15: Quality is measured from saved replies, and a person judges meaning

Code scores what has an exact answer. Each problem gets a cause, which says what to improve next. Real datasets stay outside the public repository (ARCHITECTURE D14).

### Decision 16: The prompt asks for short claims

A prompt asking for every needed fact, with conditions, was measured blind against the current one and rejected by a rule fixed beforehand (F4-9, `docs/lld/prompt-completeness-experiment.md`). A gentler wording asking only for conditions and exceptions was rejected the same way (F4-10): both made the model leave more questions without a claim.

## 8. Known Bugs and Limitations

### Known bugs

1. ~~Uppercase `.PDF` files are silently skipped.~~ **Fixed 2026-12-09 (Phase 3).**
2. ~~If no PDF is readable, existing `data/` files are left in place.~~ Kept on purpose (LLD D-4).
3. ~~`documents.jsonl` and `pages.jsonl` are not written atomically; an abort during the write can leave partial files.~~ **Fixed 2026-12-09 (Phase 2):** temp files + `os.replace`. Remaining gap: Limitation 14.
4. ~~Duplicates are fully extracted before being discarded.~~ **Fixed 2026-12-09:** hashed before parsing.
5. The report prints "1 pages". *Deferred (cosmetic; would regenerate the golden report).*
6. ~~A PDF with a broken page tree raises an untranslated pypdf error, crashing the run.~~ **Fixed 2026-12-09 (Phase 3):** page list loaded inside the translation boundary.
7. ~~AES-encrypted PDFs fail because `cryptography` is not installed.~~ **Fixed 2026-12-09 (Phase 3):** `pypdf[crypto]`. (AES-256 crashed the run; AES-128 was stored as empty pages blamed on OCR.)
8. 0-page PDFs were ingested silently as "0 pages". **Fixed 2026-12-09 (Phase 3):** fail with "no pages found" (LLD D-3).

### Limitations

1. Scanned PDFs are not supported through OCR yet.
2. Complex multi-column layouts may have incorrect reading order.
3. Tables may lose their original structure.
4. Exact duplicate detection does not detect near-duplicates.
5. A blank page and an image-only page are indistinguishable from extracted text alone.
6. PDF page-label metadata may disagree with the document's table of contents.
7. Special Unicode characters, ligatures, and embedded font subsets need further testing.
8. Headers, footers, and repeated boilerplate remain in page text.
9. Mid-sentence line breaks are preserved; relevant to quote verification (Feature 5).
10. Only the top level of the input folder is scanned.
11. Long documents: every run re-extracts everything (synthetic 300-page PDF ≈ 0.4 s; real files likely 5–20× slower per page), with no progress output.
12. ~~A page whose extraction crashed is listed with blank pages.~~ **Fixed 2026-12-09 (Phase 3):** separate "failed to extract" heading. The report shows page numbers only, not the error message.
13. All committed pages are held in memory until the end of the run. *Streaming deferred until a real pile is measured to need it (TODO).*
14. The two output files are replaced one after the other, not as one transaction: a crash between the two renames leaves new pages with old documents (LLD D-6; pinned by a test). `load_corpus` refuses such files (Feature 2).
15. Nothing prevents two ingest runs writing the same output folder (lock deferred, LLD D-7). A power cut shortly after a run can lose the newest output (`fsync` withdrawn, LLD D-9; re-run ingest).
16. A pypdf error we haven't seen yet can still crash the run (loudly); the full translation table is deferred. An encrypted PDF with a broken page list is reported as "encrypted with a password"; a file deleted mid-run as "not a readable PDF".
17. Mixed-case names sort uppercase first, which also decides which duplicate is kept.
18. Chunks can lose their heading, and a cut can separate a table's header from its values (headings and tables deferred). A fact longer than the overlap, or across a page break, is split; quote verification can't detect an incomplete answer.
19. Languages without spaces: a whole line counts as one word, so `max_words` doesn't limit it (`max_chars` deferred).
20. Keyword search needs shared words: no synonyms, and "method" doesn't match "methods". A shared word is also not an answer: "battery capacity" finds "System capacity 12.4 kW"; the model has to recognise that, which is tested but not guaranteed (Feature 6).
21. The search index is rebuilt on every run (1.9 s for 10,000 chunks).
22. A verified quote may not support its claim, or only part of it. A real quote can also be rejected (words hyphenated across lines, curly apostrophes). Both happened in Feature 7: one false claim passed; a changed capital and a quote joined from two places removed claims that looked right. Joined quotes are accepted since F5-7, a changed first capital since F5-8. Hyphenated words removed 3 claims with the first rejected prompt (F4-9) and 2 with the second (F4-10), none with the prompt in use.
23. The model's wording can vary between runs, and it only sees what search found.
24. On the real PDFs, search missed at least one source for 8 of 12 questions, and none of those answers was complete (Feature 7).

Do not fix all these limitations immediately. Evaluate them when they become relevant to the product requirements.

## 9. Feature Roadmap

Source of truth: `TODO.md`. Features are implemented sequentially, with approval at each milestone.

| # | Feature | Concept | Needs LLM API | Status |
|---|---|---|---|---|
| 1 | PDF → pages | Text extraction, normalization, content-addressed ids | No | Done, approved 2026-12-09 |
| 2 | Chunking | Why and how to split text; chunk size trade-offs | No | Done, approved 2026-12-09 |
| 3 | Keyword retrieval (BM25) | Lexical search, ranking, tokenization | No | Done, approved 2026-12-10 |
| 4 | Answer generation (OpenAI) | Prompting, grounding, structured output, the context window | Yes | Done, approved 2026-12-10 |
| 5 | Answer verification | Guardrails: code-side checking of LLM output | No | Done, approved 2026-12-10 |
| 6 | Coverage (no gate) | Recognising questions the documents don't answer | Yes | Done, approved 2026-12-10 |
| 7 | Evaluation harness | Measuring answer quality, regression testing | Yes | Done, approved 2026-12-11 |
| 8 | Better search | Embeddings, word forms, rank fusion (measured); 8 passages | Yes (embeddings) | Done, approved 2026-12-11 |
| 9 | Answer cache | Deterministic replay | No | Pending |

## 10. Learning Progress

Update this section after meaningful learning sessions.

| Topic | Status | Notes |
|---|---|---|
| Python dataclasses | Introduced | `Document` and `Page` |
| Frozen dataclasses | Introduced | Immutable data models |
| SHA-256 hashing | Understood | Content changes → new `doc_id` → cache invalidation |
| Physical page number vs. page label | Discussed | Re-explained once; confirmed on `03` |
| Unicode normalization (NFKC) | Understood | Normalize both sides with the same function before comparing |
| PDF extraction with pypdf | Discussed | Overview done; deep-dive at imports |
| `ingest.py` control flow | Discussed | Return data vs print: testability understood, reuse not yet |
| Pytest fixtures and test isolation | Understood | `tmp_path`, factory fixtures |
| `monkeypatch`, test-first for a bug | Introduced | Patch where the name is looked up; watch the test fail first |
| Exception translation at a boundary | Discussed | Q1 partly answered (ingest.py unchanged; missed the other pypdf calls) |
| Specific vs broad `except` | Introduced | Not answered; re-taught with the mechanic analogy; not yet checked |
| Context window / tokens for long docs | Introduced | 300 pages ≈ 200k tokens; why retrieval exists |
| Debugging with VS Code / pdb | Introduced | Breakpoints, conditional breakpoints, call stack |
| Virtual environments, editable installs | Introduced | `.venv`, `pip install -e ".[dev]"` |
| Code vs LLM responsibilities | Discussed | Why the LLM never parses PDFs |
| Extraction vs validation vs interpretation | Discussed | Validation annotates, never mutates |
| JSONL storage | Introduced | Document and page records |
| Dependency injection, composition root | Introduced | `IngestPipeline(extractor, sink)`; `main()` wires |
| `Protocol` (structural typing) | Introduced | `PdfBackend`, `CorpusSink` |
| Fakes vs mocks | Introduced | `FakeBackend`, `ListSink` |
| Golden / characterization tests | Introduced | Pin output before a refactor |
| Context managers, unit of work | Introduced | Commit only on clean exit; exit order not yet checked |
| Generators and laziness | Introduced | `pages()`; resource must stay open while consumed |
| Result objects | Introduced | `Ingested / Duplicate / Failed` with `match` |
| Git / GitHub / CI | Introduced | First push; Actions matrix |
| Atomic publish (temp file + `os.replace`) | Introduced | Same-folder rule explained; why atomic-per-file ≠ atomic-per-pair. Exercise on the old `"w"` open not yet answered |
| Lazy parsing and where errors surface | Introduced | Bug 6: pypdf parses the page list on first `reader.pages` access |
| Silent vs loud failures | Introduced | AES-128 (silent wrong data) vs AES-256 (crash) |
| Reproduce first, test fails for the right reason | Introduced | Used for every Phase 3 fix |
| Evaluating safeguards ("problems we have") | Discussed | User challenged the original Phase 2 plan and drove the re-evaluation; scope reduced to one real bug |
| Chunking strategies | Discussed | User refined the design: exact offsets without re-joining, `max_words` including overlap, honest limits of overlap |
| Character offsets and slicing | Discussed | `re.finditer` spans; worked example `(0,64) (39,95) (65,125)` |
| Property-based tests, planting bugs | Introduced | 300 generated pages, fixed seed |
| Data validation at the boundary | Introduced | `load_corpus` |
| BM25 / keyword retrieval | Discussed | User asked for the exact IDF formula, empty-query handling and engine independence. Questions on ranking and IDF not yet answered (§11) |
| Tokenization, stopwords | Discussed | User required contraction handling so negation survives, and approved removing `s`/`t` |
| Inverted index | Introduced | Like the index at the back of a book |
| Replaceable boundary without an interface class | Discussed | User asked for a later move to Elasticsearch without extra abstractions now |
| Keyword vs semantic search | Introduced | Warranty exercise answered correctly (semantic: "warranty" ≈ "coverage"; BM25 scores 0 with no shared words). Embedding = vector of meaning; BM25 strong on exact terms ("Q2 2025"), weak on synonyms. Forecast-vs-Actual question: answered "keyword" (half right: BM25 gets the period but not forecast vs actual; semantic risks the wrong period; neither resolves the ambiguity — code must, TODO Fix 5) |
| Grounding and hallucination | Discussed | User asked whether the model could make up information |
| Prompt assembly (RAG) | Discussed | User asked to see the exact prompt and specified `--show-prompt` |
| Structured output vs truth | Introduced | Question not yet answered (§11) |
| Verifying model output (guardrails) | Introduced | User chose to hide only the failed claim; questions not yet answered (§11) |
| Exact vs fuzzy matching | Introduced | `33` vs `32`: similar is not the same |
| Two kinds of mistakes in a filter | Introduced | Gate: caught 13 of 13, but refused 19 of 31 good questions |
| Testing a prompt change | Introduced | Before and after, one change, repeated tries; user approved extra tries for stronger evidence |
| Choosing a model, tokens and cost | Discussed | User asked for a local vs OpenAI comparison and for cost estimates before paid runs |
| Embeddings and hybrid search | Introduced | Feature 8: measured locally and with OpenAI, then deferred. The user approved each paid step; questions not yet answered (§11) |
| RAG evaluation | Discussed | User specified the metrics, asked for a diagnosis of the search misses, and graded the first run. Questions not yet answered (§11) |
| Matching tolerance and meaning (case) | Understood | Answered 2026-12-12: `MW` would match `mW`, citing milliwatts for a megawatt claim. Added: forgive one observed habit, in one direction |
| How prompt instructions interact | Understood | Answered 2026-12-12: the model can't be sure no condition applies, so it returns nothing. Added: the prompt offers the empty list as a safe exit; a hypothesis, not measured |
| Held-out data, question-writing bias | Discussed | Answered 2026-12-12: copied page words make BM25 match easily. Added by the assistant: that biases the embeddings test toward rejection (one-directional, not noise); re-check |

Update statuses based on what the user can explain independently, not merely what the assistant has explained.

## 11. Current Pending Work

### Feature 1 — phases (done)

| Step | Status |
|---|---|
| LLD written and approved | Done |
| Phase 1: restructure (classes, DI, golden test) | Done, approved 2026-12-09 |
| Code review fixes 1–3 (per-run `kept`, per-page error test, unknown outcome) | Done |
| First GitHub push + CI | Done |
| Phase 2: safe publishing (reduced scope; rest deferred, see TODO) | Done, approved 2026-12-09 |
| Phase 3: robustness (reduced scope: bug 6, 0 pages, `.PDF`, AES, failed pages; rest deferred, see TODO) | Done, approved 2026-12-09 |
| Feature 1 final approval | Given 2026-12-09 |

The old `pdf_extractor.py` function-by-function deep-dive is superseded: that module no longer exists.

### Feature 2 — steps

| Step | Status |
|---|---|
| Design (refined by the user: offsets, `max_words` includes overlap, limits of overlap) | Approved 2026-12-09 |
| 2a: `load_corpus` and consistency checks | Done, approved |
| 2b: `Chunk`, `chunk_page` | Done, approved |
| 2c: `chunk_corpus`, inspect command | Done, approved |
| 2d: docs | Done |
| Feature 2 final approval | Given 2026-12-09 |

### Feature 3 — steps

| Step | Status |
|---|---|
| Design (refined by the user: IDF, empty queries, replaceable engine, contractions) | Approved 2026-12-10 |
| 3a: `tokenize` | Done, approved |
| 3b: `BM25Index` | Done, approved |
| 3c: search command, sample questions | Done, approved |
| 3d: docs | Done, approved |
| Feature 3 final approval | Given 2026-12-10 |

### Feature 4 — steps

| Step | Status |
|---|---|
| Design, with local and OpenAI models compared | Approved 2026-12-10 |
| Modules and tests grouped into folders (user's request) | Done, approved |
| 4a: OpenAI client | Done, approved |
| 4b: claims with sources | Done, approved |
| 4c: `ask` command, `--show-prompt`, live tests | Done, approved |
| 4d: docs | Done, approved |
| Feature 4 final approval | Given 2026-12-10 |

### Feature 5 — steps

| Step | Status |
|---|---|
| Design, with matching rules compared (user's choice: hide only the failed claim) | Approved 2026-12-10 |
| 5a: `verify_answer` | Done, approved |
| 5b: `ask` shows only verified claims | Done, approved |
| 5c: docs | Done, approved |
| Feature 5 final approval | Given 2026-12-10 |

### Feature 6 — steps

| Step | Status |
|---|---|
| Design: gate measured and rejected | Approved 2026-12-10 |
| 6a: model tested on harder questions; questions added to the tests | Done, approved |
| 6b: prompt sentence against claims of absence | Done, approved |
| 6c: docs | Done, approved |
| Feature 6 final approval | Given 2026-12-10 |

### Feature 7 — steps

| Step | Status |
|---|---|
| Design | Approved 2026-12-10 |
| 7a: dataset and search scores | Done, approved |
| 7b: answer runs, grading, report | Done, approved |
| 7c: first paid run, graded by the user | Done, approved |
| 7d: docs | Done, approved |
| Feature 7 final approval | Given 2026-12-11 |

### Feature 8 — steps

| Step | Status |
|---|---|
| Design (embeddings + BM25, compared with word forms) | Approved 2026-12-11 |
| 8a: embedding models compared (paid, about $0.005) | Done; embeddings not built (agreed with the user) |
| Step 1: 8 passages; answer run graded by the user | Done, approved |
| Docs | Done, approved |
| Feature 8 final approval | Given 2026-12-11 |

The next change (several quotes per claim) starts with a design for approval; no code before that.

### Open questions

- Should citations always show both numbers ("p. 1, PDF page 4")?
- Repeated passages (the "Implementation note" on five pages of `03`) can fill the search results. Do the real PDFs do this? (Footers need nothing: idf discounts them, F3-7.)
- Who could write more evaluation questions, and review the expected answers? Needed before changing a setting because of the scores.
- Are the four product PDFs (text, tables, headings, English) typical of the whole pile? Decides the deferred headings/tables work and `max_words`.

### Unanswered exercises

- NFKC REPL exercise (`"x²"`, `"½"`).
- Which code changes if pypdf is replaced with PyMuPDF?
- pypdf `page.images` on `04_scanned_image_only.pdf`: how could a backend tell a scanned page from a blank one?
- Why a 100% verification pass rate would mean little if an LLM extracted the text.
- Why might catching broadly be acceptable for one page but riskier when opening the file? (re-taught; re-check)
- Why did moving the hash before parsing create a new way for the run to crash?
- In `_ingest_one`, which context manager exits first when a page raises, and why must the document not be committed?
- Why does `run()` yield an outcome only after `_ingest_one` returns?
- Why did making `kept` a local variable fix the "duplicate of itself" bug?
- Broken-page-list run: the good PDF was lost from the run, but old `data/` survived. Which Phase 2 change made the second part true?
- Why does `_count_pages` raise `NO_PAGES` itself instead of letting the pipeline skip `num_pages == 0`?
- `test_find_pdfs_accepts_any_case_of_the_extension`: which wrong implementation does `x.pdf.txt` catch, and which does `y.pdfx` catch?
- Before 3c, which line of our code turned the AES-128 decryption failure into an empty page instead of an error?
- Why is a failed page still stored in `pages.jsonl` (with empty text) instead of being left out?
- In the old `_write_jsonl`, which line destroyed the previous output, and at what moment? (Not the `write` call.)
- Why would chunks cleaned up for search (no line breaks, footer removed) break Feature 5's quote verification?
- Why does `load_corpus` return tuples, and why is `Corpus` frozen?
- Why does `_line_units` look for a newline only between two consecutive words instead of splitting the page into lines?
- "What is the inspection record's system capacity?": which chunk of `01` p.1 answers it, which question words can BM25 match there, and what would a heading prefix change?
- What would go wrong if contractions were expanded in questions but not in chunks?
- Chunk A has "inverter" once in 50 terms, chunk B twice in 400. Which ranks higher, and which setting would favour B?
- "What is the battery capacity?" finds "System capacity 12.4 kW": what could code check to notice, and why isn't "reject scores below 2" a good rule?
- `ask` gives a wrong answer. What does `--show-prompt` tell you about whether search or the model is at fault?
- The schema only allows passage numbers that exist. Which citation mistake does that prevent, and which can still happen?
- The model quotes real words but cites the wrong passage. What happens, and why not silently fix the citation?
- `Total 5` is under Q1 and Q2. Why is the quote `Total 5` rejected for a true claim about Q2, and what could the model have quoted instead?
- `ask` prints "Quotes found on the cited pages". What do you know for certain, and what must you still check?
- The model answers "32 modules were replaced" and quotes `Modules inspected 32`. Would Feature 5 remove it, and why?
- Why is "the passages that search found do not answer this" always safe to say, while "the document does not say" isn't?
- A question needs two sources, and search finds only one, at rank 1. What are its MRR and Recall@5, and which warns you?
- Sources at ranks 1, 1, 39 and 6: what are Recall@5 and MRR, and which would make you think all is well?
- `SOL-TEST-014`: which search would you trust for an exact code, and why still combine them? (Answered by the assistant; re-check)
- A quote passes in two parts: what has code proved about its claim, and what must the grader still check?
- How could we tell whether 8 passages helped a question whose sources were already sent? (Answered by the assistant: repeated runs; re-check)
- (Answered by the assistant in 7c; re-check) A quote is real and on the cited page, yet the claim is false. What does the quote check prove?

### Immediate next action

Held-out questions, step 2: someone writes 10 questions in `evaluation-holdout/questions-template.md` (outside the repo) following `docs/evaluation-questions.md`; the writer is not chosen yet. Then step 3: the assistant converts them word for word and checks them with `load_dataset` (free); step 4: a baseline run (~$0.004) graded blind. The embeddings rule is already fixed (Feature 8 §6). Words hyphenated across lines wait until they remove a claim with the current prompt. Prompt wording for completeness was tried twice and rejected (F4-9, F4-10).

## 12. Instructions for New ChatGPT Conversations

Act as the user's AI engineering mentor and architecture reviewer.

When this document is provided:

1. Read the project context.
2. Identify the current milestone.
3. Continue from the documented pending work.
4. Do not restart explanations for concepts the user has already understood.
5. Explain technical decisions with examples and trade-offs.
6. Challenge assumptions when appropriate.
7. Do not assume the implementation is correct just because it exists.
8. Follow the roadmap in §9 (`TODO.md`); do not substitute a generic RAG pipeline.

Your role is to help the user become an independent AI/backend engineer.

## 13. Instructions for Claude Code

In addition to `CLAUDE.md`, follow these instructions:

- Inspect the actual repository before making claims about implementation status.
- Use `PROJECT_CONTEXT.md` as the cross-session project handoff.
- Use `TODO.md` as the source of truth for the roadmap and outstanding tasks.
- Use `ARCHITECTURE.md` for detailed architecture decisions.
- Use `LEARNINGS.md` for detailed learning notes.
- Do not modify `PROJECT_CONTEXT.md` without presenting proposed updates for review.
- Do not silently change decisions documented in this file.
- At the end of a substantial session, propose updates to this document.
- Never move to the next feature without explicit user approval.

---

## 14. Session Handoff Log

Append a short entry after each substantial working session.

### 2026-12-08

**Feature / topic:** Feature 1 review

**What was completed:**
- Walkthrough of `models.py`, `pdf_extractor.py` (overview), `ingest.py`, `conftest.py`.
- Ingestion run on the synthetic dataset; output inspected and compared with predictions.
- Debugger setup (`.vscode/launch.json`) and live trace.
- Design discussion: extraction vs validation vs interpretation.

**Concepts learned:**
- Content-addressed identity and cache invalidation.
- Normalizing both sides before comparison.
- Test isolation with `tmp_path`.

**Questions still unresolved:**
- See §11 Open questions.

**Technical decisions made:**
- Page labels are reported faithfully, not corrected from the TOC.
- `TODO.md` is the source of truth for the roadmap.

**Files changed:**
- `.vscode/launch.json` (created by user)
- `PROJECT_CONTEXT.md`

**Tests run and results:** 21 passed.

**Next session's first task:** Continue `pdf_extractor.py` deep-dive from `PdfExtractionError`.

**User approval / feature status:** Feature 1 not yet approved.

### 2026-12-09

**Feature / topic:** Feature 1 review; bug 4 fix

**What was completed:**
- `PdfExtractionError` walkthrough: exception translation, `raise ... from e`, file-level vs page-level failure handling.
- Inspected the full extraction output (report, `documents.jsonl`, all 12 pages) and its consequences for Features 2–5.
- Long-document experiment: synthetic 300-page PDF, ≈ 0.4 s, ≈ 800k chars ≈ 200k tokens.
- Fixed bug 4: `ingest.py` hashes before parsing; duplicates are never extracted; unreadable files are reported, not a crash.

**Concepts learned:**
- Exception translation; specific vs broad `except` (re-taught, not yet confirmed).
- `monkeypatch`, test-first to prove a bug fix.
- Why long documents require chunking and retrieval (context window, cost).

**Questions still unresolved:**
- See §11 Open questions and Unanswered exercises.

**Technical decisions made:**
- Hash twice (in `ingest.py` and inside `extract_pdf`) rather than pass `doc_id` into `extract_pdf`, so the identity guarantee never depends on the caller.
- `ingest.py` catches `OSError` around hashing (built-in error, so Decision 8 holds).

**Files changed:**
- `research_assistant/ingest.py`, `tests/test_ingest.py` (2 new tests)
- `ARCHITECTURE.md`, `API.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 23 passed. Ingestion output on `pdfs/` byte-identical to before the fix.

**Next session's first task:** Continue the `pdf_extractor.py` deep-dive with `file_sha256`.

**User approval / feature status:** Bug 4 fix approved. Feature 1 not yet approved.

### 2026-12-09 (continued)

**Feature / topic:** Feature 1 LLD and Phase 1 restructure; first GitHub push

**What was completed:**
- Deep-dives on `file_sha256`, `normalize_text`, `_open_reader`; experiments on edge-case PDFs, AES, memory.
- Tables and headings analysed; contextual-chunking principle added to `TODO.md`.
- Class-based LLD (`docs/lld/`), reviewed and revised; decisions LLD D-1…D-12.
- Phase 1: 8 modules, Protocols, DI, result objects, golden test; output byte-identical.
- Code review: fixed per-run `kept`, added per-page error test, unknown outcomes raise.
- Repo readiness: `.gitignore`, README, MIT license, pypdf range, CI workflow; first push.

**Concepts learned:**
- Dependency injection, Protocols, fakes, golden tests, context managers, generators, result objects (all introduced; not yet checked).

**Questions still unresolved:**
- See §11 Open questions and Unanswered exercises.

**Technical decisions made:**
- LLD D-1…D-12 (see LLD §11). Hash once via `SourceFile` (D-2) replaces hashing twice.

**Files changed:**
- `research_assistant/` (7 new modules, `ingest.py` rewritten, `pdf_extractor.py` removed), `tests/` (restructured, 40 tests)
- `docs/lld/`, `README.md`, `LICENSE`, `.gitignore`, `pyproject.toml`, `.github/workflows/tests.yml`
- `ARCHITECTURE.md`, `API.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 40 passed; CLI output identical to before. Pushed to GitHub (`c5ad1b4`, `172a5f6` CI actions bump).

**Also discussed (end of session):**
- Embeddings stay at Feature 8: they need chunks (F2), hybrid needs BM25 (F3), and the eval harness (F7) must exist to show they help. `doc_id` content hashing already enables an embedding cache.
- Keyword vs semantic on an ambiguous question (Forecast vs Actual): neither search resolves it; ambiguity is handled by code (show candidates) and by contextual chunks carrying table headings.

**Next session's first task:** Ask the user the warranty-period exercise (§11), then plan Feature 1 Phase 2. **Decided by the user (2026-12-09):** Phase 2, then Phase 3, before Feature 2. Phase 2 matters most for bug 3 (partial output files) and memory; Phase 3 for bug 6 (broken page tree crashes the run) and AES PDFs.

**User approval / feature status:** Phase 1 approved. Feature 1 not yet complete.

### 2026-12-09 (Phase 2)

**Feature / topic:** Feature 1 Phase 2, re-evaluated and reduced to safe publishing

**What was completed:**
- Warranty exercise answered (semantic search; BM25 has no shared words).
- First Phase 2 plan (streaming, truncation rollback, `fsync`, lock, exit 3, memory benchmarks) challenged by the user; each item re-checked against the code. Only bug 3 was a real problem today.
- `corpus_writer.py`: `_publish()` writes both files to `.tmp` in the output folder, then `os.replace`s pages then documents; `finally` deletes leftovers. In-memory rollback (`_PendingPages`) kept.
- 3 tests, written first: no temp files after success; old output survives a failed write (failed on the old code); failure between the two replacements leaves new pages + old documents (pins LLD D-6).
- Docs: LLD §1, §2, §4, §7, §8, §9, §10, §11 and technical notes revised; API, ARCHITECTURE D6, LEARNINGS, TODO.

**Concepts learned:**
- Atomic rename, same-filesystem requirement, `finally` vs `kill -9`; atomic per file ≠ per pair.
- Evaluating safeguards by the problem they solve and the trigger that would make them necessary.

**Questions still unresolved:**
- See §11 (new exercise on the old `"w"` open).

**Technical decisions made:**
- LLD D-6 reworded (gap accepted, tested, Feature 2 to check on load); D-7, D-8, D-12 deferred with triggers; D-9, D-11 withdrawn. Approved by the user.
- Known side effects of `os.replace`: new files get default permissions; a symlinked output file becomes a regular file.

**Files changed:**
- `research_assistant/corpus_writer.py`, `tests/test_corpus_writer.py`
- `docs/lld/feature-1-pdf-to-pages.md`, `docs/lld/LLD_TECHNICAL_NOTES.md`, `API.md`, `ARCHITECTURE.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 43 passed, also with `-X dev -W error`; golden test unchanged.

**Next session's first task:** Re-evaluate and plan Phase 3.

**User approval / feature status:** Phase 2 code approved; docs pending review. Feature 1 not yet complete.

### 2026-12-09 (Phase 3)

**Feature / topic:** Feature 1 Phase 3, re-evaluated and reduced; implemented in four steps (3a–3d)

**What was completed:**
- Experiments on the real CLI: broken `/Kids` crashed the run; a 0-page PDF passed silently; `B.PDF` was ignored; AES-256 crashed the run and AES-128 was stored as empty pages blamed on OCR (AES files built with `cryptography`, ingested without it).
- 3a: `_count_pages` loads the page list inside the translation boundary (bug 6 → `NOT_A_PDF`); 0 pages → new `NO_PAGES`.
- 3b: `find_pdfs` uses `iterdir()` + `suffix.lower()` (glob's `case_sensitive` needs Python 3.12).
- 3c: `pypdf[crypto]` in `pyproject.toml`; `encrypt_pdf` takes an `algorithm`. No production code changed.
- 3d: `format_report` lists failed pages under their own heading.
- Each step test-first; 7 new tests; `corrupt_pdf` test helper. Golden test unchanged throughout.
- Docs: LLD, technical notes, API, ARCHITECTURE (D7, D8), LEARNINGS, TODO, PROJECT_CONTEXT.

**Concepts learned:**
- Lazy parsing moves where errors surface; silent failures outrank loud ones; reproduce before fixing.

**Questions still unresolved:**
- See §11 (five new exercises from 3a–3d).

**Technical decisions made:**
- Deferred: "1 page" wording (golden churn), full translation table with `UNSUPPORTED`/`MISSING_DEPENDENCY`, error messages per failed page. Not done: "cannot read file" for files deleted mid-run. Approved by the user.
- `cryptography` unpinned (pypdf requires `>=3.1`).

**Files changed:**
- `research_assistant/errors.py`, `pypdf_backend.py`, `source_files.py`, `ingest.py`; `pyproject.toml`
- `tests/support.py`, `conftest.py`, `test_extraction.py`, `test_ingest.py`, `test_source_files.py`, `test_pipeline.py`
- `docs/lld/feature-1-pdf-to-pages.md`, `docs/lld/LLD_TECHNICAL_NOTES.md`, `API.md`, `ARCHITECTURE.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 50 passed, also with `-X dev -W error`; golden test unchanged.

**Next session's first task:** Feature 1 final approval, then the Feature 2 design.

**User approval / feature status:** 3a–3d approved; Phase 3 docs pending review. Feature 1 final approval pending.

### 2026-12-09 (Feature 2)

**Feature / topic:** Feature 2: chunking (design, 2a–2d)

**What was completed:**
- Measured the pages first: 0–471 words, no blank lines, visual lines only, so paragraph splitting was ruled out.
- Design approved after the user's refinements: offsets into `page.text` without re-joining, `max_words` including the overlap, precise limits of overlap, `end` in `chunk_id`, overlap 1.
- 2a: `corpus.load_corpus` with consistency checks (detects the LLD D-6 gap end to end); file-name constants shared with the writer.
- 2b: `Chunk` in `models.py`; `chunking.chunk_page`. Property test on 300 generated pages; two planted bugs were caught.
- 2c: `chunk_corpus` and the inspect command; real chunks of `pdfs/` reviewed.
- 2d: `docs/lld/feature-2-chunking.md`; API, ARCHITECTURE (D9), README, LEARNINGS, TODO, PROJECT_CONTEXT; LLD D-6 references updated.

**Concepts learned:**
- Chunk size trade-off, position-preserving slicing, what overlap guarantees, property tests, deterministic ids, validating at the boundary, `splitlines()` pitfalls.

**Questions still unresolved:**
- See §11 (four new exercises); what the real PDFs look like.

**Technical decisions made:**
- F2-1 exact page slices; F2-2 `max_words` includes overlap; F2-3 `chunk_id` with `end`; F2-4 chunks not stored; F2-5 loader refuses disagreeing files. Deferred with triggers: headings, tables, word-level overlap, `max_chars`, neighbouring chunks, `chunks.jsonl`.
- Correction found while implementing: the "never the previous chunk's first unit" bound is implied by the size limit today; kept explicit for a future second limit.

**Files changed:**
- `research_assistant/corpus.py`, `chunking.py` (new), `models.py`, `corpus_writer.py` (file-name constants)
- `tests/test_corpus.py`, `tests/test_chunking.py` (new)
- `docs/lld/feature-2-chunking.md` (new), `docs/lld/feature-1-pdf-to-pages.md`, `docs/lld/LLD_TECHNICAL_NOTES.md`, `API.md`, `ARCHITECTURE.md`, `README.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 92 passed, also with `-X dev -W error`.

**Next session's first task:** The Feature 3 (BM25) design. Ask what the real PDFs look like.

**User approval / feature status:** Feature 2 approved 2026-12-09; merged into `main` (branch `feature-2-chunking` kept at the user's request).

### 2026-12-10 (Feature 3)

**Feature / topic:** Feature 3: keyword retrieval (design, 3a–3d)

**What was completed:**
- Compared tokenizers and BM25 settings on 19 sample questions before designing.
- 3a: `tokenize`. 3b: `BM25Index`, with hand-computed scores and six planted bugs caught. 3c: search command and sample-question regression tests. 3d: design and project docs.

**Concepts learned:**
- IDF, saturation, length penalty, inverted index, stopwords in a small corpus, scores vs confidence, a replaceable boundary (introduced or discussed; see §10).

**Questions still unresolved:**
- See §11 (three new exercises); what the real PDFs look like.

**Technical decisions made:**
- F3-1…F3-8. F3-6 reverses the Feature 2 idea of skipping overlapping chunks. Deferred with triggers: word forms, repeated passages, saving the index, tokenizing gaps, a search `Protocol`.

**Files changed:**
- `research_assistant/tokenization.py`, `search.py` (new); `tests/test_tokenization.py`, `test_search.py`, `test_search_questions.py` (new)
- `docs/lld/feature-3-bm25.md` (new), `docs/lld/feature-2-chunking.md`, `API.md`, `ARCHITECTURE.md`, `README.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 191 passed, also with `-X dev -W error`.

**Next session's first task:** The Feature 4 design. `OPENAI_API_KEY` is needed before Feature 4 runs.

**User approval / feature status:** Feature 3 approved 2026-12-10; merged into `main`.

### 2026-12-10 (Feature 4)

**Feature / topic:** Feature 4: answer generation (design, 4a–4d)

**What was completed:**
- Compared a local model, `gpt-6-luna` and `gpt-6.1-terra` on 24 questions before designing.
- Modules and tests grouped into folders by pipeline step. Paths in earlier log entries are the old ones.
- 4a: `OpenAIClient`, tested against a fake server. 4b: `answer_question`. 4c: `ask`, `--show-prompt` and paid live tests. 4d: docs.

**Concepts learned:**
- Grounding, hallucination, RAG, structured output vs truth, tokens and cost (introduced or discussed; see §10).

**Questions still unresolved:**
- See §11 (two new exercises); the Feature 5 questions in `TODO.md`; what the real PDFs look like.

**Technical decisions made:**
- F4-1…F4-8, ARCHITECTURE D11. Deferred with triggers: neighbouring chunks, a local model, a model option.
- The user wants a token and cost estimate before any paid run.

**Files changed:**
- `research_assistant/answering/` (new); every other module moved into a folder; `tests/` mirrors it; `tests/sample_questions.py` (new); `pyproject.toml`
- `docs/lld/feature-4-answers.md` (new), the other design docs, `API.md`, `ARCHITECTURE.md`, `README.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 244 passed. Live: 24 passed, about $0.0025 (run before `--show-prompt` was added; a test confirms that the request is unchanged).

**Next session's first task:** The Feature 5 design.

**User approval / feature status:** Feature 4 approved 2026-12-10; merged into `main`.

### 2026-12-10 (Feature 5)

**Feature / topic:** Feature 5: answer verification (design, 5a–5c)

**What was completed:**
- Compared four matching rules on 43 saved model quotes and on bad quotes made by hand.
- 5a: `verification.py`; ten planted bugs caught. 5b: `ask` shows only verified claims. 5c: docs.

**Concepts learned:**
- Guardrails, designing output so it can be checked, exact vs fuzzy matching, honest labels (introduced; see §10).

**Questions still unresolved:**
- See §11 (two new exercises); what the real PDFs look like.

**Technical decisions made:**
- F5-1…F5-6, ARCHITECTURE D12. The user chose to hide only the failed claim. Deferred with triggers: hyphenated words and apostrophes, comparing numbers, showing removed statements, a second model as judge.

**Files changed:**
- `research_assistant/answering/verification.py` (new), `ask.py`; comments in `question_answering.py` and `common/text_normalization.py`
- `tests/answering/test_verification.py` (new), `test_ask.py`, `test_live_answers.py`
- `docs/lld/feature-5-verification.md` (new), the Feature 1 and 4 designs, `API.md`, `ARCHITECTURE.md`, `README.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 283 passed. Live: 24 passed, about $0.0025.

**Next session's first task:** The Feature 6 design.

**User approval / feature status:** Feature 5 approved 2026-12-10; merged into `main`.

### 2026-12-10 (Feature 6)

**Feature / topic:** Feature 6: coverage (design, 6a–6c)

**What was completed:**
- Measured gate rules on 31 answerable and 13 unanswerable questions; the gate was rejected.
- 6a: 72 paid calls: 60 of 60 unanswerable tries gave no claim; one false claim of absence found. 6b: one prompt sentence, measured before and after. 6c: docs.

**Concepts learned:**
- False positives and negatives, deciding not to build, testing prompt changes, absence vs not found (introduced; see §10).

**Questions still unresolved:**
- See §11 (three new exercises); what the real PDFs and questions look like, which Feature 7 needs.

**Technical decisions made:**
- F6-1…F6-4, ARCHITECTURE D13. Deferred with triggers: a gate for numbers, a second model as judge.

**Files changed:**
- `research_assistant/answering/question_answering.py` (one sentence in the prompt); `pyproject.toml` (cost note)
- `tests/sample_questions.py`, `tests/retrieval/test_search_questions.py`, `tests/answering/test_live_answers.py`
- `docs/lld/feature-6-coverage.md` (new), the Feature 3, 4 and 5 designs, `API.md`, `ARCHITECTURE.md`, `README.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 295 passed. Live: 41 passed. All paid runs of Feature 6 together: about $0.013.

**Next session's first task:** The Feature 7 design.

**User approval / feature status:** Feature 6 approved 2026-12-10; merged into `main`.

### 2026-12-11 (Feature 7)

**Feature / topic:** Feature 7: evaluation (design, 7a–7d)

**What was completed:**
- 7a: dataset loading and search scores. The misses were diagnosed: mostly different wording or word forms.
- 7b: answer runs, grading, report. 7c: one paid run (15 calls, about $0.0034), graded by the user. 7d: docs.

**Concepts learned:**
- Recall, MRR, fair comparison of chunk sizes, finding the failing step, overfitting (introduced or discussed; see §10).

**Questions still unresolved:**
- See §11 (three new exercises, two open questions).

**Technical decisions made:**
- F7-1…F7-6, ARCHITECTURE D14. No settings changed. Deferred with triggers: a second model as judge, several causes per answer.
- The user decided that the product PDFs are not confidential, so passages may be sent to OpenAI.

**Files changed:**
- `research_assistant/evaluation/`, `tests/evaluation/` (new)
- `docs/lld/feature-7-evaluation.md` (new), the Feature 3, 5 and 6 designs, `API.md`, `ARCHITECTURE.md`, `README.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 359 passed. The 43 live tests were not run: the prompt, model and settings did not change.

**Next session's first task:** The Feature 8 design, once the user approves starting it.

**User approval / feature status:** Feature 7 approved 2026-12-11; merged into `main`.

### 2026-12-11 (Feature 8)

**Feature / topic:** Feature 8: better search (design, 8a, step 1, docs)

**What was completed:**
- Word forms, local and OpenAI embeddings, and rank fusion measured on the free search scores; the prediction that
  embeddings would fix search was not confirmed. The user agreed to build only the change that held up.
- Step 1: 8 passages instead of 5. One paid answer run (about $0.005), graded by the user, and the live tests (about $0.005).

**Concepts learned:**
- Embeddings, stemming, rank fusion, fixing a threshold before looking, chance results, a moving bottleneck (introduced; see §10).

**Questions still unresolved:**
- See §11 (two new exercises). New questions are needed for the embeddings comparison.

**Technical decisions made:**
- F8-1…F8-3. Deferred with triggers: embeddings, word forms, reranking.

**Files changed:**
- `research_assistant/retrieval/search.py`, `research_assistant/evaluation/retrieval.py`; five tests
- `docs/lld/feature-8-search.md` (new), the Feature 3 and 4 designs, `API.md`, `ARCHITECTURE.md`, `README.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 359 passed. Live: 43 passed with 8 passages.

**Next session's first task:** The design of several quotes per claim.

**User approval / feature status:** Feature 8 approved 2026-12-11; merged into `main`.

### 2026-12-12 (Feature 5 follow-up)

**Feature / topic:** Quotes in parts (F5-7)

**What was completed:**
- Design B approved: code splits a rejected quote, no prompt change. Measured on the saved runs, then implemented
  with 15 tests; 12 planted bugs (one missing test added, one change shown to make no difference).

**Concepts learned:**
- Measuring a fix on saved outputs, showing skipped text, equivalent planted bugs (introduced; see LEARNINGS).

**Questions still unresolved:**
- See §11 (one new exercise). The user is grading the two claims that are now shown.

**Technical decisions made:**
- F5-7; ARCHITECTURE D12 extended.

**Files changed:**
- `research_assistant/answering/verification.py`, `tests/answering/test_verification.py`
- `docs/lld/feature-5-verification.md`, `API.md`, `ARCHITECTURE.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 374 passed. No paid calls.

**Next session's first task:** see §11 Immediate next action.

**User approval / feature status:** Approved 2026-12-12; merged into `main`.

### 2026-12-12 (prompt experiment)

**Feature / topic:** Asking the model for complete answers (F4-9)

**What was completed:**
- Design approved with a decision rule fixed in advance. 90 paid answers (two prompts, three rounds, same saved passages)
  and the live tests with the new prompt, about $0.035. The user graded one round of each blind, from one document.
- Result: 3 complete answers against 2, but more unsupported claims (4 against 3 unsupported or false), more answers left
  empty, one invalid reply and one failed live test. The prompt was kept unchanged.

**Concepts learned:**
- Blind grading, fixing all but one variable, instructions that make a model refuse, deciding by a rule set beforehand.

**Questions still unresolved:**
- Why the new wording made the model return nothing more often (a guess is in the experiment doc).

**Technical decisions made:**
- F4-9: the prompt stays as it was.

**Files changed:**
- `docs/lld/prompt-completeness-experiment.md` (new), `docs/lld/feature-4-answers.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 374 passed. Live, with the new prompt: 42 of 43.

**Next session's first task:** see §11 Immediate next action.

**User approval / feature status:** The user decided to keep the prompt; docs approved 2026-12-12 and merged into `main`.

### 2026-12-12 (changed first capital)

**Feature / topic:** A quote whose first letter the model capitalised (F5-8)

**What was completed:**
- Design approved: lower only the first letter, only toward an all-lowercase page word, only when the quote as written
  is nowhere on the page. Implemented with 4 tests (8 cases); 8 planted bugs (one missing test added, two shown to make
  no difference). Rescore of all saved claims: 133 of 134 unchanged, one removed claim now shown.

**Concepts learned:**
- Loosening a rule only where the strict one found nothing, so earlier results can't change (see LEARNINGS).

**Questions still unresolved:**
- See §11 (one new exercise). The newly shown claim needs grading.

**Technical decisions made:**
- F5-8; ARCHITECTURE D12 extended.

**Files changed:**
- `research_assistant/answering/verification.py`, `tests/answering/test_verification.py`
- `docs/lld/feature-5-verification.md`, `API.md`, `ARCHITECTURE.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** 382 passed. No paid calls.

**Next session's first task:** see §11 Immediate next action.

**User approval / feature status:** Approved 2026-12-12; merged into `main`.

### 2026-12-12 (regrading after the quote fixes)

**Feature / topic:** Grading the claims shown since F5-7 and F5-8

**What was completed:**
- The user graded the three newly shown claims from one document: all supported, all three answers complete. Runs now
  4 of 12 (5 passages) and 3 of 12 (8 passages); no answer is incomplete because of the quote check.
- Dated notes added; the original figures are kept.

**Concepts learned:**
- Crediting a fix on saved replies for free; telling a day-to-day model difference from a setting's effect.

**Questions still unresolved:**
- None new.

**Technical decisions made:**
- None: 8 passages stay (F8-1).

**Files changed:**
- `docs/lld/feature-7-evaluation.md`, `docs/lld/feature-8-search.md`, `LEARNINGS.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** no code changed. No paid calls.

**Next session's first task:** see §11 Immediate next action.

**User approval / feature status:** Docs approved 2026-12-12; merged into `main`.

### 2026-12-12 (second prompt experiment)

**Feature / topic:** A gentler wording: only "including any condition or exception that applies" (F4-10)

**What was completed:**
- Design approved with a rule fixed in advance, including a new condition against leaving answerable questions empty.
  45 paid answers with the new wording on the saved passages, compared with the three saved rounds of the current
  prompt; live tests with the new wording. About $0.019.
- Result: 7 answerable questions without a claim over three rounds against 3, and 42 of 43 live tests (the same
  question failed as in F4-9). Rejected without grading, since no grade could change the decision.

**Concepts learned:**
- Testing the explanation of a failure; stopping once a fixed rule has failed (see LEARNINGS).

**Questions still unresolved:**
- Why asking for conditions makes the model answer less often (one new exercise in §11).

**Technical decisions made:**
- F4-10: the prompt stays as it was.

**Files changed:**
- `docs/lld/prompt-completeness-experiment.md` (§7), `docs/lld/feature-4-answers.md`, `LEARNINGS.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** no code changed. Live, with the new wording: 42 of 43.

**Next session's first task:** see §11 Immediate next action.

**User approval / feature status:** The user accepted the result and kept the prompt; docs approved 2026-12-12 and merged into `main`.

### 2026-12-12 (held-out questions)

**Feature / topic:** New evaluation questions that nothing is tuned on

**What was completed:**
- Design approved: 10 held-out questions in a separate private folder (no code change), 4 direct, 2 scenario,
  2 across documents, 2 not answered; written from a real task with the documents closed; not by the assistant.
- Step 1: a writing guide (`docs/evaluation-questions.md`, invented examples only), a template and README in the
  private folder, and the embeddings decision rule recorded before any question exists (Feature 8 §6).

**Concepts learned:**
- Held-out data; how question wording can favour keyword search; fixing a decision rule before the data exists.

**Questions still unresolved:**
- Who writes the questions. One new exercise in §11.

**Technical decisions made:**
- Embeddings only if at least 2 of 10 held-out questions gain every source sent and none loses one.

**Files changed:**
- `docs/evaluation-questions.md` (new), `docs/lld/feature-8-search.md`, `TODO.md`, `PROJECT_CONTEXT.md`

**Tests run and results:** no code changed. No paid calls.

**Next session's first task:** see §11 Immediate next action.

**User approval / feature status:** Step 1 and this entry approved 2026-12-12; merged into `main`. Steps 2–4 wait for the questions.

### 2026-12-12 (understanding questions)

**Feature / topic:** Three open exercises

**What was completed:**
- The user answered all three; the core of each was right. See §10 for what the assistant added.

**Concepts learned:**
- Case carries meaning; instructions interact through the prompt's escape; question wording can bias an evaluation.

**Questions still unresolved:**
- Re-check the held-out bias question: what it means for the embeddings decision.

**Technical decisions made:**
- None.

**Files changed:**
- `PROJECT_CONTEXT.md`

**Tests run and results:** no code changed.

**Next session's first task:** see §11 Immediate next action.

**User approval / feature status:** Approved 2026-12-12; merged into `main`.

### Session template

**Date:**

**Feature / topic:**

**What was completed:**
- 

**Concepts learned:**
- 

**Questions still unresolved:**
- 

**Technical decisions made:**
- 

**Files changed:**
- 

**Tests run and results:**

**Next session's first task:**

**User approval / feature status:**
