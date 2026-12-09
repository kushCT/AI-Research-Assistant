# API

Contracts between modules and for the command line, as implemented (Feature 1, Phases 1–3).
Full signatures, design rationale and planned changes: [docs/lld/](docs/lld/).

## Data types (`research_assistant.models`)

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

## `research_assistant.errors`
- `FailureReason` (enum): `UNREADABLE_FILE`, `NOT_A_PDF`, `PASSWORD`, `NO_PAGES`. The value is
  the human-readable reason used in the report.
- `PdfExtractionError(reason, file_name, detail="")`: the only exception that leaves the
  PDF layer for a bad file. Attributes `.reason`, `.file_name`, `.detail`.
- `describe_failure(file_name, reason, detail="") -> str`: `"<file>: <reason> (<detail>)"`.

## `research_assistant.text_normalization`
### `normalize_text(text: str) -> str`
Pure function: NFKC, removes NUL, collapses spaces/tabs, trims line ends, at most one blank
line, strips. `normalize_text("  ﬁle\t\tname  ")` → `"file name"`

## `research_assistant.source_files`
- `find_pdfs(folder) -> list[Path]`: files directly in `folder` (not subfolders) whose
  extension is `.pdf` in any case (`.PDF`, `.Pdf`), sorted by exact name (uppercase first).
- `file_sha256(path) -> str`: hex SHA-256, read in 64 KiB blocks.
- `SourceFile(path, doc_id)` (frozen), property `file_name`. Create only with
  `SourceFile.from_path(path)`, which hashes the file once; raises `OSError` if unreadable.

## `research_assistant.extractor`
- `PdfBackend` (Protocol): `open(path)` → context manager yielding an `OpenPdf`
  (`num_pages`, `iter_pages() -> Iterator[RawPage]`). Raises `PdfExtractionError` for a bad file.
- `RawPage(page_number, label, text, error=None)`: what a backend returns per page, before normalization.
- `PageExtractor(backend, normalize=normalize_text)`:
  `with extractor.open(source) as extracted:` gives an `ExtractedDocument` with
  `.document` and a lazy `.pages()` generator of `ExtractedPage(page, error)`.
  A page that failed to extract is still yielded, with `text == ""` and `error` set.

## `research_assistant.pypdf_backend`
`PypdfBackend`: the only module that imports pypdf. Opens files encrypted with an empty
password, RC4 or AES (AES needs `cryptography`, installed via `pypdf[crypto]`); a real
password → `PASSWORD`; not parseable or a broken page list → `NOT_A_PDF`; no pages →
`NO_PAGES`. The page list is loaded and checked before any page is read. A malformed
page-label table falls back to `1, 2, 3…`.

## `research_assistant.corpus_writer`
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

## `research_assistant.ingest`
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
python -m research_assistant.ingest <folder> [--out data]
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
