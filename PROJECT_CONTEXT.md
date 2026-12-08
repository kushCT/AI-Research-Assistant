# AI Research Assistant — Project Context

> **Purpose:** This document is the shared source of truth for the project. It helps Claude Code and ChatGPT continue work across conversations without losing technical decisions, implementation status, or learning progress.
>
> **Source-of-truth rule:** `TODO.md` is authoritative for the roadmap and outstanding work. If this file conflicts with `TODO.md`, `TODO.md` wins and this file must be updated.
>
> **Last updated:** 2026-12-09
> **Current milestone:** Feature 1 — PDF → pages
> **Project status:** Feature 1 implemented and validated against the synthetic PDF dataset; bug 4 (duplicate extraction) fixed and approved; `pdf_extractor.py` deep-dive in progress (`PdfExtractionError` done); Feature 1 approval pending.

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
- pypdf for PDF extraction
- pytest for testing; fpdf2 (test-only) to generate PDFs inside tests
- JSONL for storing extracted document and page records

Decided for later features (see `CLAUDE.md`):

- **LLM provider: OpenAI.** All model calls live in one module so the provider can be swapped.

Other choices, such as embedding models and storage for search indexes, should be evaluated when their corresponding features are reached.

Do not introduce dependencies prematurely.

## 4. Current Architecture

### Existing project structure

```text
AI-Research-assistant/
│
├── research_assistant/
│   ├── __init__.py
│   ├── models.py            # Document, Page (no imports beyond dataclasses)
│   ├── pdf_extractor.py     # one PDF -> Document + list[Page]; only module importing pypdf
│   └── ingest.py            # folder -> data/*.jsonl + report; CLI entry point
│
├── tests/
│   ├── conftest.py          # fixtures: make_pdf, encrypt_pdf
│   ├── test_pdf_extractor.py
│   └── test_ingest.py
│
├── pdfs/                    # input PDFs (synthetic dataset, see §6)
├── data/                    # generated output, git-ignored
├── .vscode/launch.json      # debugger config: -m research_assistant.ingest pdfs/
│
├── pyproject.toml
├── CLAUDE.md
├── ARCHITECTURE.md
├── LEARNINGS.md
├── API.md
├── TODO.md
└── PROJECT_CONTEXT.md
```

The project is not yet a git repository. Inspect the actual repository before assuming the structure has not changed.

### Current data flow

```text
pdfs/*.pdf  (top level, lowercase .pdf, sorted by file name)
   |
   v
ingest_folder()            ingest.py
   |
   v
extract_pdf()              pdf_extractor.py
   open -> SHA-256 doc_id -> page labels -> extract_text() -> normalize_text()
   |
   v
Document + list[Page]      models.py (frozen dataclasses)
   |
   v
duplicate check (doc_id)   ingest.py
   |
   v
data/documents.jsonl, data/pages.jsonl + console report
```

### Target pipeline

```text
PDFs -> [1 extract pages] -> [2 chunk] -> [3 search index]
question -> [3 retrieve] -> [6 coverage gate] -> [4 LLM: claims + quotes] -> [5 verify quotes] -> answer + sources
```

Numbers are feature numbers from `TODO.md`. Built so far: **1**.

## 5. Implemented Feature — Feature 1: PDF → pages

**Status:** Built, awaiting approval. **23 tests passing** (13 extractor, 10 ingest), verified 2026-12-09.

### `models.py`

Contains two frozen dataclasses and no logic:

**Document**
- `doc_id`: SHA-256 hash of the PDF bytes.
- `file_name`: file name without folder.
- `num_pages`: physical page count.

**Page**
- `doc_id` and `file_name` for provenance; every page carries its own source.
- `page_number`: physical position, 1-based. Used for identity.
- `page_label`: printed label from the PDF's page-label table ("iv", "37"); falls back to `str(page_number)`.
- `text`: normalized extracted text; `""` if the page has no text layer. Empty pages are kept.

### `pdf_extractor.py`

Responsible for:

- Opening PDF files using pypdf. This is the only module that imports pypdf.
- Translating pypdf errors into one `PdfExtractionError` (not a PDF, corrupt, or real password).
- Opening PDFs encrypted with an empty password (print/copy restrictions only).
- Computing the document SHA-256 hash (`file_sha256`, 64 KiB blocks).
- Retrieving page labels; a malformed label table falls back to `1, 2, 3…`.
- Extracting text page by page; a page that fails to extract becomes `""`.
- Normalizing text (`normalize_text`): NFKC, remove NUL, collapse spaces/tabs, trim line ends, at most one blank line, strip.

### `ingest.py`

Responsible for:

- Scanning the top level of the input folder for lowercase `*.pdf` files.
- Processing PDFs in file-name order.
- Hashing each file before parsing and skipping exact duplicates by `doc_id` without extracting them; the file whose name sorts first is kept.
- Recording failed files (unreadable, not a PDF, password) and continuing with the rest.
- Writing `documents.jsonl` and `pages.jsonl` (sorted keys; byte-identical output for identical input).
- Reporting documents, empty pages, duplicates, and failures.
- CLI: `python -m research_assistant.ingest <folder> [--out data]`. Exit codes: 0 written, 1 no readable PDFs (nothing written), 2 folder not found.

### Testing

Tests generate their own PDFs (`make_pdf`, `encrypt_pdf`) in an isolated `tmp_path` per test. They cover normalization, page numbering, page labels, empty pages, content hashing, corrupt, encrypted and unreadable files, ordering, duplicates (including that a duplicate is never extracted), the report, and CLI output.

Verified result: **23 passed** (2026-12-09). Re-run before relying on it.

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

Sorted keys, one record per line, rebuilt from scratch on each run.

### Decision 7: Failure isolation

A bad file is reported and skipped; a bad page becomes `""`.

### Decision 8: pypdf

Pure Python, BSD license. Swapping libraries changes only `pdf_extractor.py`.

### Decision 9: The LLM never parses PDFs

`page.text` must come from code that cannot invent text. Otherwise quote verification would compare the LLM against its own transcription.

## 8. Known Bugs and Limitations

### Known bugs

1. Uppercase `.PDF` files are silently skipped.
2. If no PDF is readable, existing `data/` files are left in place.
3. `documents.jsonl` and `pages.jsonl` are not written atomically.
4. ~~Duplicates are fully extracted before being discarded.~~ **Fixed 2026-12-09:** hashed before parsing.
5. The report prints "1 pages".
6. Possible, unverified: an unencrypted PDF with a broken page tree may raise an untranslated pypdf error from `extract_pdf`, crashing the run (pages load lazily, outside `_open_reader`).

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
12. A page whose extraction crashed is indistinguishable from a blank page in the report.

Do not fix all these limitations immediately. Evaluate them when they become relevant to the product requirements.

## 9. Feature Roadmap

Source of truth: `TODO.md`. Features are implemented sequentially, with approval at each milestone.

| # | Feature | Concept | Needs LLM API | Status |
|---|---|---|---|---|
| 1 | PDF → pages | Text extraction, normalization, content-addressed ids | No | Built, awaiting approval |
| 2 | Chunking | Why and how to split text; chunk size trade-offs | No | Pending |
| 3 | Keyword retrieval (BM25) | Lexical search, ranking, tokenization | No | Pending |
| 4 | Answer generation (OpenAI) | Prompting, grounding, structured output, the context window | Yes | Pending |
| 5 | Answer verification | Guardrails: code-side checking of LLM output | No | Pending |
| 6 | Coverage gate | Deciding not to call the LLM | No | Pending |
| 7 | Evaluation harness | Measuring answer quality, regression testing | Yes | Pending |
| 8 | Semantic + hybrid search | Embeddings, vector similarity, rank fusion | Yes (embeddings) | Pending |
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
| Chunking strategies | Not started | Feature 2 |
| BM25 / keyword retrieval | Not started | Feature 3 |
| Embeddings and hybrid search | Not started | Feature 8 |
| RAG evaluation | Not started | Feature 7 |

Update statuses based on what the user can explain independently, not merely what the assistant has explained.

## 11. Current Pending Work

### Feature 1 — Complete the learning review

| Step | Status |
|---|---|
| 1. Walk through `pdf_extractor.py` function by function | In progress: imports and `PdfExtractionError` done; next `file_sha256` |
| 2. Understand `ingest.py` | Done |
| 3. Review `conftest.py` and extractor tests | `conftest.py` done; test files skipped by user |
| 4. Review ingestion tests | Skipped by user |
| 5. Trace one PDF through the pipeline | Done (trace and debugger) |
| 6. Run against the sample PDFs | Done |
| 7. Review implementation and limitations | Done |
| 8. Obtain explicit user approval for Feature 1 | Pending |

**Do not start Feature 2 until the user explicitly approves Feature 1.**

### Open questions

- Should citations always show both numbers ("p. 1, PDF page 4")?
- Should `normalize_text` move to its own module before Feature 5?
- Should the remaining known bugs (§8: 1, 2, 3, 5, 6) be fixed before Feature 1 approval? Bug 4 done.
- Should Feature 1 strip repeated footers/boilerplate, or leave that to a later stage? (Consider Decision 9 and what Feature 5 compares quotes against.)
- What does the real PDF pile look like (count, length, scanned)?

### Unanswered exercises

- NFKC REPL exercise (`"x²"`, `"½"`).
- Which code changes if pypdf is replaced with PyMuPDF?
- `extract_pdf` and `.images` on `04_scanned_image_only.pdf`.
- Why a 100% verification pass rate would mean little if an LLM extracted the text.
- Is `normalize_text` a second responsibility of `pdf_extractor.py`?
- Why might catching broadly be acceptable for one page but riskier when opening the file? (re-taught; re-check)
- Why did moving the hash before `extract_pdf` create a new way for the run to crash?

### Immediate next action

Continue the `pdf_extractor.py` deep-dive with `file_sha256`, then `normalize_text`, `_open_reader`, `extract_pdf`, one function at a time, without changing files.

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
