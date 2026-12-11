# API

Contracts between modules and for the command line, as implemented (Features 1 to 8).
Full signatures, design rationale and planned changes: [docs/lld/](docs/lld/).

## Data types (`research_assistant.common.models`)

### `Document`
| Field | Type | Meaning |
|---|---|---|
| `doc_id` | `str` | SHA-256 hex of the file's bytes |
| `file_name` | `str` | File name (no folder) |
| `num_pages` | `int` | Physical page count |

### `Page`
| Field | Type | Meaning |
|---|---|---|
| `doc_id` | `str` | The `Document` it belongs to |
| `file_name` | `str` | Copied from the document, for readable citations |
| `page_number` | `int` | Physical position, 1-based |
| `page_label` | `str` | Printed page label ("iv", "37"); falls back to `str(page_number)` |
| `text` | `str` | Normalized text; `""` if the page has no text layer or failed to extract |

### `Chunk`
A piece of one page: `text == page.text[start:end]`, always.

| Field | Type | Meaning |
|---|---|---|
| `chunk_id` | `str` | `"{doc_id}:{page_number}:{start}-{end}"`; deterministic |
| `doc_id`, `file_name`, `page_number`, `page_label` | | Copied from the page, for citations |
| `start`, `end` | `int` | Character offsets (Python `str` indices) into `Page.text`; `end` exclusive |
| `text` | `str` | The slice; never starts or ends with whitespace |

## `research_assistant.ingestion.errors`
- `FailureReason` (enum): `UNREADABLE_FILE`, `NOT_A_PDF`, `PASSWORD`, `NO_PAGES`. The value is
  the human-readable reason used in the report.
- `PdfExtractionError(reason, file_name, detail="")`: the only exception that leaves the
  PDF layer for a bad file. Attributes `.reason`, `.file_name`, `.detail`.
- `describe_failure(file_name, reason, detail="") -> str`: `"<file>: <reason> (<detail>)"`.

## `research_assistant.common.text_normalization`
### `normalize_text(text: str) -> str`
Pure function: NFKC, removes NUL, collapses spaces/tabs, trims line ends, at most one blank
line, strips. `normalize_text("  ﬁle\t\tname  ")` → `"file name"`

## `research_assistant.ingestion.source_files`
- `find_pdfs(folder) -> list[Path]`: files directly in `folder` (not subfolders) whose
  extension is `.pdf` in any case (`.PDF`, `.Pdf`), sorted by exact name (uppercase first).
- `file_sha256(path) -> str`: hex SHA-256, read in 64 KiB blocks.
- `SourceFile(path, doc_id)` (frozen), property `file_name`. Create only with
  `SourceFile.from_path(path)`, which hashes the file once; raises `OSError` if unreadable.

## `research_assistant.ingestion.extractor`
- `PdfBackend` (Protocol): `open(path)` → context manager yielding an `OpenPdf`
  (`num_pages`, `iter_pages() -> Iterator[RawPage]`). Raises `PdfExtractionError` for a bad file.
- `RawPage(page_number, label, text, error=None)`: what a backend returns per page, before normalization.
- `PageExtractor(backend, normalize=normalize_text)`:
  `with extractor.open(source) as extracted:` gives an `ExtractedDocument` with
  `.document` and a lazy `.pages()` generator of `ExtractedPage(page, error)`.
  A page that failed to extract is still yielded, with `text == ""` and `error` set.

## `research_assistant.ingestion.pypdf_backend`
`PypdfBackend`: the only module that imports pypdf. Opens files encrypted with an empty
password, RC4 or AES (AES needs `cryptography`, installed via `pypdf[crypto]`); a real
password → `PASSWORD`; not parseable or a broken page list → `NOT_A_PDF`; no pages →
`NO_PAGES`. The page list is loaded and checked before any page is read. A malformed
page-label table falls back to `1, 2, 3…`.

## `research_assistant.storage.corpus_writer`
- `CorpusSink` (Protocol): `document(doc)` → context manager yielding a `PageWriter`
  (`add(page)`). The document is committed only if the block finishes without an exception.
- `JsonlCorpusWriter(out_dir)`: context manager. On a clean exit with at least one committed
  document, publishes `documents.jsonl` and `pages.jsonl` (sorted keys, UTF-8): both are
  written to hidden `.tmp` files in `out_dir` first, then each is moved into place with
  `os.replace`. Otherwise writes nothing, so existing output stays. If writing fails, the old
  files are left unchanged and the temp files are deleted. Committed records are held in
  memory until the end.
  **Limitation:** each file is replaced atomically, but the pair is not. A failure between the
  two replacements leaves a new `pages.jsonl` next to the old `documents.jsonl`; re-run ingest.

## `research_assistant.storage.corpus`
- `load_corpus(data_dir) -> Corpus`: reads `documents.jsonl` and `pages.jsonl` (written by
  ingest) and checks that they agree. `Corpus` (frozen): `documents`, `pages` (tuples, in file order).
- Raises `CorpusError` naming the problem (and file and line) if a file is missing or malformed,
  there are no documents, a document is listed twice, a page has no document or a different file
  name than its document, or a document's pages aren't exactly 1…`num_pages` in order. Fix:
  re-run ingest.

## `research_assistant.retrieval.chunking`
- `chunk_page(page, max_words=250, overlap_lines=1) -> list[Chunk]`: chunks of at most `max_words`
  words (overlap included), cut at line ends; lines longer than `max_words` are cut at words. A
  page within `max_words` is one chunk. Empty or whitespace-only page → `[]`. Raises `ValueError`
  for `max_words < 1` or `overlap_lines < 0`. Starts and ends strictly increase; every word of the
  page is in at least one chunk.
- `chunk_corpus(pages, max_words=250, overlap_lines=1) -> list[Chunk]`: every page's chunks, in
  page order. Chunks are computed, never stored.

### Inspect CLI
```bash
python -m research_assistant.retrieval.chunking <data> [--file NAME [--page N]] [--max-words 250] [--overlap-lines 1]
```
Prints a summary per document, or a document's or page's chunks with offsets, word counts, ids
and text. Exit codes: 0 shown, 1 corpus can't be loaded or file/page not found, 2 usage error.

## `research_assistant.retrieval.tokenization`
- `tokenize(text) -> list[str]`: search terms, in order, repeats kept; `[]` if there are none. Use
  it for both chunks and questions. Lowercases, expands contractions, drops possessive `'s` and
  `STOPWORDS`, keeps decimals whole.
  `tokenize("Don't exceed the system's 2.5kW limit")` → `["not", "exceed", "system", "2.5", "kw", "limit"]`

## `research_assistant.retrieval.search`
- `SearchHit(chunk, score)` (frozen). Scores only rank the hits of one question.
- `BM25Index(chunks, k1=1.5, b=0.75)`: in-memory index, fixed once built. Raises `ValueError` for
  `k1 < 0` or `b` outside 0–1.
  - `.search(question, top_k=8) -> list[SearchHit]`: best first, ties in corpus order. Only chunks
    sharing a term with the question; `[]` if none do. Raises `ValueError` for `top_k < 1`.
    **This method is the contract for any search engine:** raw question in, `SearchHit`s out, and
    a failure raises instead of returning `[]`.
  - `.explain(question, chunk) -> dict[str, float]`: points per matching term, adding up to the
    score. BM25 only, for debugging. Raises `ValueError` if the chunk isn't in the index.

### Search CLI
```bash
python -m research_assistant.retrieval.search <data> "<question>" [--top-k 8]
```
Prints the search terms, then each hit's source, score, points per term and the lines containing a
term. Exit codes: 0 search ran (also when nothing matched), 1 corpus can't be loaded, 2 usage error.

## `research_assistant.answering.llm`
- `LlmError`: the model gave no usable reply. The message is written for the user.
- `Completion(data, input_tokens, output_tokens)` (frozen): the reply's JSON object and the tokens billed.
- `LlmClient` (Protocol): `complete_json(instructions, prompt, schema) -> Completion`. Raises `LlmError` on
  any failure.

## `research_assistant.answering.openai_client`
The only module that imports openai.
- `OpenAIClient(model="gpt-6-luna", timeout=30.0)`: an `LlmClient`. Raises `LlmError` if `OPENAI_API_KEY` is
  not set. Temporary failures are retried twice.
- `build_request(instructions, prompt, schema, model="gpt-6-luna") -> dict`: everything sent to OpenAI except
  the API key.
- `cost_in_dollars(input_tokens, output_tokens) -> float`: estimate for `gpt-6-luna`.

## `research_assistant.answering.question_answering`
- `answer_question(question, chunks, llm) -> Answer`: one model call, or none if `chunks` is empty. Raises
  `LlmError` if the call fails or the reply has the wrong format.
- `Answer(claims, input_tokens, output_tokens)` (frozen). No claims means the chunks don't answer the question.
- `Claim(text, quote, chunk)` (frozen). `chunk` gives the file and page. **`quote` is not checked**: use `verify_answer`.
- `build_prompt(question, chunks) -> (instructions, prompt, schema)`: the arguments for `complete_json`.

## `research_assistant.answering.verification`
- `verify_answer(answer) -> VerifiedAnswer`: checks every claim's quote against its chunk. No model call.
- `VerifiedAnswer(claims, rejected)` (frozen): `VerifiedClaim`s and the `Claim`s that failed, each in the model's
  order. Both empty means the model made no claims.
- `VerifiedClaim(text, evidence, chunk)` (frozen): `evidence` is the page's own text, as whole lines.
- `find_evidence(quote, text) -> str | None`: the whole lines containing the quote, or `None` unless it is there
  exactly once. Only spacing may differ, and words and numbers can't be cut. A quote that isn't there as a whole may
  be made of up to `MAX_PARTS` (3) parts, cut at sentence ends, line breaks and "…", each of at least `MIN_PART_WORDS`
  (3) words, each there exactly once and in the text's order. Then every line from the first part to the last is
  returned, including what the quote skipped. If the quote (or part) as written is nowhere in the text, its first
  letter may be a capital where the text's word is all lowercase: `"The operator"` matches `"…, the operator"`, `"MW"`
  never matches `"mW"`.
  `find_evidence("32", "Site A\nModules inspected 32")` → `"Modules inspected 32"`; `"3"` → `None`

### Ask CLI
```bash
python -m research_assistant.answering.ask <data> "<question>" [--top-k 8] [--show-prompt]
```
Prints the verified claims with the page's lines and sources, how many statements were removed because their
quote could not be confirmed, then the tokens used and the estimated cost. With `--show-prompt` it
prints the instructions, input, response schema and settings instead, without creating a client or needing a
key. Exit codes: 0 done (also when there is no answer or every quote failed), 1 corpus can't be loaded or the model call failed, 2
usage error.

## `research_assistant.evaluation.dataset`
- `load_dataset(folder, corpus) -> Dataset`: raises `DatasetError` naming the problem if the files are malformed, disagree,
  or don't fit the ingested PDFs (exactly the same files; every quote on its page exactly once, ignoring whitespace).
- `Dataset(name, version, questions)`, `Question(id, text, sources, expected_answer, notes)` and
  `Source(doc_id, page_number, start, end, text)` (all frozen). No sources: the documents don't answer the question.

### Dataset format
`questions.json`:
```json
{"dataset": "pumps", "version": 1, "questions": [{"id": "Q-01", "question": "How often is the pump serviced?"}]}
```
`ground_truth.json`, with the same questions in the same order:
```json
{"dataset": "pumps", "version": 1,
 "documents": [{"file_name": "pump.pdf", "doc_id": "<SHA-256 of the file>"}],
 "answers": [{"id": "Q-01", "question": "How often is the pump serviced?", "expected_answer": "Twice a year.",
              "support": "answered", "flags": [],
              "sources": [{"file_name": "pump.pdf", "page_number": 3, "quote": "Service the pump twice a year."}]}]}
```
`doc_id` is in ingest's `documents.jsonl`. For a question that the documents don't answer, `support` is `"not_answered"`
and `sources` is empty. `flags` and the optional `missing_information` are notes shown to the person grading. Other fields are ignored.

## `research_assistant.evaluation.retrieval`
- `Settings(max_words, overlap_lines, k1, b)` (frozen): the defaults are the app's.
- `rank_sources(questions, pages, settings) -> list[Ranking]`: one per question that has sources.
- `Ranking(question_id, ranks, words)` (frozen): `.recall_at(k)`, `.recall_within(words)`, `.reciprocal_rank()`.
- `source_rank(source, chunks) -> int | None`: position of the first chunk containing the whole source.

### Retrieval evaluation CLI
```bash
python -m research_assistant.evaluation.retrieval <dataset> <data> [--max-words N …] [--overlap-lines N …] [--k1 X …] [--b X …] [--words 1750]
```
Prints each source's rank and the scores, including all@8: questions with every source in the top 8, which is what the
model is sent; with other values, compares every combination with today's settings. Free.
Exit codes: 0 measured, 1 corpus or dataset can't be used, 2 usage error.

## `research_assistant.evaluation.answers`
- `find_passages(questions, corpus)`: each question with the chunks that `ask` would send by default.
- `highest_cost(question, passages) -> (tokens, dollars)`: estimated input tokens, and the cost of the longest reply.
- `ask_all(work, llm, max_cost) -> Iterator[Reply]`: stops before a call that could exceed `max_cost`, by estimate.
- `Reply(question_id, question, passages, answer, error)` (frozen): a failed call has an `error` and no `answer`.
- `describe_conditions(dataset, corpus) -> dict`: settings, prompt, model, PDF ids and Git commit.
- `save_run(path, conditions, replies)`, `load_run(path) -> (conditions, replies)`.

### Answer run CLI
```bash
python -m research_assistant.evaluation.answers <dataset> <data> [--send] [--max-cost 0.02]
```
Without `--send`: prints the estimate, sends nothing and needs no key. With it: one call per question that search finds
passages for, saved after every reply to `<dataset>/runs/<time>.json`. Exit codes: 0 estimated or every question
answered without an error, 1 a call failed, the cost limit was reached, or the corpus, dataset or key can't be used, 2 usage error.

## `research_assistant.evaluation.report`
- `match_replies(dataset, replies) -> list[Item]`: pairs replies with questions and applies `verify_answer`. Raises
  `DatasetError` if a question has changed since the run. Failed calls are left out.
- `Item(question, reply, shown)` (frozen): `.sources_sent()`; `.clear_cause()` is `None` if a person has to decide.
- `Grade(claims, complete, cause)`: a person's judgement of one answer.
- `find_problems(item, grade) -> dict[str, str] | None`: problem → cause. `{}` is a correct answer, `None` not fully graded.
- `describe(items, grades, replies, total) -> str`: the report.

### Report CLI
```bash
python -m research_assistant.evaluation.report <dataset> <data> <run.json> [--grade]
```
Prints the scores of a saved run. `--grade` first asks for the grades that are missing and saves them after each question
to `<run>.grades.json`; it can be stopped and continued. Free. Exit codes: 0 reported, 1 a file can't be used, 2 usage error.

## `research_assistant.ingestion.ingest`
- `IngestPipeline(extractor, sink).run(paths) -> Iterator[FileOutcome]`: one outcome per file,
  in input order. Each file is hashed before parsing; an exact duplicate (same `doc_id`
  earlier in the same run) is never extracted.
- Outcomes (frozen): `Ingested(document, empty_pages, failed_pages)`,
  `Duplicate(file_name, kept_file_name)`, `Failed(file_name, reason, detail)` with `.message`.
- `IngestSummary.record(outcome)`; unknown outcome types raise `TypeError`.
- `format_report(summary) -> str`. Pages with no text (blank or scanned) and pages whose
  extraction failed are listed under separate headings.

### CLI
```bash
python -m research_assistant.ingestion.ingest <folder> [--out data]
```
| Exit code | Meaning |
|---|---|
| 0 | At least one document ingested; files written |
| 1 | No readable PDFs; nothing written (existing output kept) |
| 2 | Folder doesn't exist |

An unexpected error (a bug, a full disk) is not caught: Python prints the traceback and exits
with 1, the same code as "no readable PDFs". Existing output is kept.

**Output files** (JSON Lines, one record per line, keys sorted, rebuilt each run):
`<out>/documents.jsonl`, `<out>/pages.jsonl`

Example `pages.jsonl` line:
```json
{"doc_id": "9e13fb…86d0", "file_name": "solar-guide.pdf", "page_label": "1", "page_number": 1, "text": "Chapter 2: Cleaning. Panels should be cleaned twice a year."}
```
