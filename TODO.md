# TODO

## Features
| # | Feature | Concept | Needs LLM API | Status |
|---|---|---|---|---|
| 1 | PDF → pages | Text extraction, normalization, content-addressed ids | No | **Done, approved 2026-12-09** ([LLD](docs/lld/feature-1-pdf-to-pages.md)) |
| 2 | Chunking | Why and how to split text; chunk size trade-offs | No | **Done, approved 2026-12-09** ([design](docs/lld/feature-2-chunking.md)) |
| 3 | Keyword retrieval (BM25) | Lexical search, ranking, tokenization | No | **Done, approved 2026-12-10** ([design](docs/lld/feature-3-bm25.md)) |
| 4 | Answer generation (OpenAI) | Prompting, grounding, structured output, the context window | Yes | **Done, approved 2026-12-10** ([design](docs/lld/feature-4-answers.md)) |
| 5 | Answer verification | Guardrails: code-side checking of LLM output | No | **Done, approved 2026-12-10** ([design](docs/lld/feature-5-verification.md)) |
| 6 | Coverage (no gate) | Recognising questions the documents don't answer | Yes | **Done, approved 2026-12-10** ([design](docs/lld/feature-6-coverage.md)) |
| 7 | Evaluation harness | Measuring answer quality, regression testing | Yes | **Done, approved 2026-12-11** ([design](docs/lld/feature-7-evaluation.md)) |
| 8 | Better search | Embeddings, word forms, rank fusion (measured); 8 passages | Yes (embeddings) | **Done, approved 2026-12-11** ([design](docs/lld/feature-8-search.md)) |
| 9 | Answer cache | Deterministic replay | No | Pending |

## Tables (deferred in the Feature 2 design; trigger: the real PDFs have tables)
Problem: PDFs have no table concept. Extraction keeps rows on lines but loses columns
(`Total 2.0 2.4 2.5 2.9`). A wrong-column answer ("Q2 = 2.5") can still pass quote
verification, because the number exists on the page.
Found 2026-12-09: pypdf `extraction_mode="layout"` recovers columns as spaces, but
`normalize_text` collapses runs of spaces and destroys them again.
- **Fix 1, extraction:** detect tables (pdfplumber, deterministic) into separate `Table`
  records (`doc_id`, `page_number`, rows of cells). `Page.text` stays unchanged.
- **Fix 2, chunking:** render each row self-describing, e.g.
  `Total: Q1 2025 = 2.0 | Q2 2025 = 2.4 | …`, so a chunk boundary can never separate a
  value from its column header. Considered in the Feature 2 design; deferred with Fix 1.
- **Fix 3, verification:** require quotes that pair header and value (`Q2 2025 = 2.4`),
  not a bare number. Rendered rows aren't verbatim page text, so verify against the
  `Table` cells, not `Page.text`.
- **Fix 4, strictest:** the LLM returns which cell (`table`, `row`, `column`); code reads
  the value and inserts it. The model never writes the number.
- **Fix 5, ambiguity:** if several tables match (e.g. Forecast vs Actual) or no row fits,
  show the candidates; don't pick one silently.
- Feature 7: the first real PDFs do contain tables. One source was in a table row cut by a chunk boundary; no wrong
  answer came from a lost column. Still deferred; trigger for Fixes 1, 4, 5: a wrong answer because of a table.

## Headings (deferred in the Feature 2 design; trigger: the real PDFs have headings)
Problem: PDFs have no heading concept, only larger/bolder text. `extract_text()` drops
font info, so headings are plain lines. A chunk from the middle of a long section (or
from the next page) loses the heading that says what it is about.
Found 2026-12-09: no sample PDF has bookmarks (`reader.outline` empty). Font size
separates roles cleanly on `01` p.1 (via pypdf `visitor_text`): 21.0 bold = title,
13.0 bold = section headings, 9.5 = body, 8.0 = footer.
- **Detection (deterministic):** A. bookmarks when present (author-written, page-level);
  else B. font size/weight relative to the document's body size (most common size by
  characters; compute per document, never hard-code); C. numbering patterns
  (`1.`, `2.3`, `Chapter 4`) only as a supporting signal. No LLM (Decision 9).
- **Storage:** separate `Heading(doc_id, page_number, level, text)` records; `Page.text`
  stays unchanged.
- **Chunking:** split at section boundaries where possible; prefix each chunk with its
  heading path, e.g. `[Field Manual > 1. Before the visit]`. The prefix is context
  for search and the LLM, not quotable: Feature 5 still verifies against `Page.text`.
- **Citations:** could include the section ("p. 1, §1 Before the visit").
- **Bonus:** text smaller than body size identifies footers (helps Limitation 8).
- Risks: bold words inside paragraphs, documents where the most common size isn't body
  text, headings at a page bottom whose section continues on the next page.
- Open: do the real PDFs have bookmarks?

**Principle (tables and headings): every chunk must carry the context needed to understand
it on its own** (contextual chunking). Not met yet, and visible in real output: chunk 2 of
`01` p.1 starts with cleaning instructions, but its heading "4. Cleaning and maintenance" is
only in chunk 1. Adding headings later needs no data migration: chunks are recomputed from
pages, and the heading path becomes a separate field that search indexes but nobody quotes.

## Known limitations / ideas (not scheduled)
- Scanned PDFs: no OCR; empty pages are only reported.
- No de-hyphenation or header/footer removal (revisit if they hurt search quality).
- Duplicates: the file whose name sorts first is kept ("a-copy.pdf" sorts before "a.pdf").
- Only the top level of the input folder is scanned, not subfolders.
- Ingestion rebuilds everything each run; incremental ingest when the pile is large
  (skip files whose `doc_id` is already in `documents.jsonl`). Measured 2026-12-08:
  synthetic 300-page text PDF ≈ 0.4 s; real PDFs likely 5–20× slower per page.
- No progress output during long runs.
- Mixed-case names sort uppercase first, which also decides which duplicate is kept
  ("B.PDF" is kept over an identical "a.pdf").
- An encrypted PDF with a broken page list is reported as "encrypted with a password".
- A file deleted mid-run is reported as "not a readable PDF" (`detail` shows the cause).

## Feature 1 phases (see LLD §10)
- ~~**Phase 2:**~~ Done 2026-12-09, reduced scope: temp files + `os.replace`, cleanup on
  failure. Fixed bug 3.
- ~~**Phase 3:**~~ Done 2026-12-09, reduced scope: broken page list translated (bug 6),
  0-page PDFs fail, any-case `.pdf` (bug 1), `pypdf[crypto]` for AES (bug 7), failed pages
  reported separately.
- **Feature 1 final approval:** given 2026-12-09.
- ~~Before Feature 4:~~ `OPENAI_API_KEY` is set in the shell profile (never in code or chat).

## Next, from the Feature 7 results (each needs its own approval; design doc §5, §6)
- ~~**Feature 8, search:**~~ Done: 8 passages; embeddings and word forms measured and deferred (see below).
- ~~**Several quotes per claim:**~~ Done as a Feature 5 follow-up, without a prompt change: code accepts a quote made of up
  to three parts of the page (F5-7).
- ~~**Ask for every condition and exception:**~~ Measured 2026-12-12 and rejected (F4-9,
  [experiment](docs/lld/prompt-completeness-experiment.md)): one more complete answer, but more unsupported claims, more
  questions left unanswered and a failed live test. ~~A gentler wording~~ (only conditions and exceptions) was also
  measured and rejected (F4-10): more questions left without a claim (7 against 3 over three rounds), and a failed live test.
- ~~**Quote check:** accept a changed first capital.~~ Done (F5-8): one claim came back, the other 133 unchanged.
- **More questions,** written by someone else, before changing a setting because of these scores. Started 2026-12-12:
  a guide ([evaluation-questions.md](docs/evaluation-questions.md)), a template in a separate private folder for 10
  held-out questions, and the embeddings rule fixed in advance (Feature 8 §6). Waiting for a writer.

## Deferred from Feature 7
- **A second model that judges support or coverage** (also from Features 5 and 6). Trigger: grading by hand becomes the bottleneck,
  and there are enough grades to check the judge against.
- **Several causes per incomplete answer.** Trigger: the single cause leads to a wrong decision about what to fix.

## Deferred from Feature 8 (design doc §6)
- **Embeddings combined with BM25.** Trigger: 5 to 10 new questions; the decision rule is already fixed (design doc §6). Then the fixed comparison: 150-word chunks, about
  2,200 words of passages, BM25 alone against BM25 with OpenAI's small model.
- **Word forms (stemming).** Alone they made the top 8 worse (6 to 4 of 12). Reconsider with embeddings.
- **Reranking with a second model.** Trigger: sources are found but ranked too low to be sent.

## For Feature 8 (found in Feature 6)
Keyword search misses the answer to 2 of 12 reworded questions: "How big is the solar installation?" and "How many
panels did the inspector check?". They are in `MISSED_BY_SEARCH`, and a test fails, as good news, once search finds them.

## Deferred from Feature 6 (each with its trigger; design doc §6)
- **A gate for numbers and years that aren't in the documents.** Trigger: a false answer about one.
- ~~**A second model that judges coverage.**~~ Reconsidered in Feature 7: not now (see above).

## Deferred from Feature 5 (each with its trigger; design doc §6)
- **Real quotes that get rejected:** words hyphenated across lines, curly apostrophes, a changed capital, part of
  an identifier. Trigger: statements are removed for such a reason on real PDFs. A changed first capital happened in
  Feature 7 and is accepted since F5-8; joined quotes since F5-7. **Hyphenated words removed 3 claims** in the rejected
  prompt-experiment runs (F4-9) and 2 in the second (F4-10), none with the prompt in use: next candidate if it happens
  with the current prompt.
- **Comparing the numbers in a claim with its evidence.** Trigger: a claim has a wrong number next to a real quote.
- **Showing the removed statements** for debugging. Trigger: one needs debugging.
- ~~**A second model that judges whether a quote supports the claim.**~~ Reconsidered in Feature 7: not now (see above).

## Deferred from Feature 4 (each with its trigger; design doc §3–§6)
- **Neighbouring chunks for the LLM** (F4-6). A fact longer than the overlap is split, and quote
  verification can't see that an answer is incomplete. Trigger: an answer is wrong or incomplete because its
  passage was cut.
- **A local model.** Trigger: confidential PDFs. Compare it on the sample questions first.
- **Choosing the model on the command line.** Trigger: a second model is in regular use.

## Deferred from Feature 3 (each with its trigger; design doc §7)
- **Word forms** ("method" vs "methods"). Trigger: Feature 7 shows they cost answers.
  **It did:** they contributed to missed sources. Measured in Feature 8: deferred (see above).
- **Repeated passages filling the results** (the "Implementation note" on five pages of `03`).
  Trigger: real PDFs do this.
- **Saving the index to disk.** Trigger: building it (1.9 s for 10,000 chunks) makes commands
  noticeably slow on the real PDFs.
- **Tokenizing gaps:** line-end hyphens, `v1.2`, `.5`, `dont`, names that are stopwords ("IT",
  "Model A"), other languages. Trigger: real PDFs or questions contain them.
- **`Protocol` for search engines.** Trigger: a second engine.
- ~~Tune `k1` (1.5), `b` (0.75) in Feature 7.~~ Measured: hardly any effect, so unchanged. `top_k` changed from 5 to 8 in Feature 8.

## Deferred from Feature 2 (each with its trigger; design doc §8)
- **Word-level overlap inside lines longer than `max_words`.** Trigger: a real PDF extracts
  whole paragraphs as single lines.
- **Character limit (`max_chars`) next to `max_words`.** Trigger: PDFs in languages without
  spaces (a Chinese line counts as one word).
- ~~**Giving the LLM the neighbouring chunks** of a retrieved one.~~ Decided in Feature 4: not now (see above).
- **`chunks.jsonl`.** Trigger: something needs chunk text without the pages.
- ~~Tune `max_words` (250) and `overlap_lines` (1) in Feature 7.~~ Measured: 150 words looks promising, but 12 questions
  are too few to switch. "One chunk per page" was not compared.

## Deferred from Phase 3 (each with its trigger)
- **"1 page" not "1 pages"** (bug 5). Cosmetic; changes the golden report. Trigger: the
  golden snapshot is regenerated for a real reason.
- **Full ordered translation table** with `UNSUPPORTED` and `MISSING_DEPENDENCY` reasons
  (notes §3.2). Trigger: a real PDF raises a library error we don't translate.
- **Error message per failed page in the report** (`Ingested` keeps only page numbers).
  Trigger: a failed page needs debugging.

## Deferred from Phase 2 (each with the trigger that would make it necessary)
- **Streaming writer + file-handle reading + `pages()`-after-close guard + `tracemalloc`
  test** (LLD §8, notes §5.5). Trigger: a real ingest run that is measurably slow or uses
  too much memory. Measure the real pile first.
- **Output-folder lock** (LLD D-7, D-12). Trigger: ingest runs automatically or concurrently.
- **Exit code 3 for unexpected aborts** (LLD D-8). Trigger: a script or CI step must tell
  "tool crashed" from "no readable PDFs" (both are 1 today).
- ~~**Check that the two files agree on load**~~ Done in Feature 2 (`corpus.load_corpus`);
  catches the two-file gap (LLD D-6).
- Not doing: `fsync` (LLD D-9 withdrawn; output is rebuildable).
