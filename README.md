# AI Research Assistant

Ask questions about a pile of PDFs in plain English and get answers where every fact
carries a verifiable source: **document, page and exact quote**.

The design rule is *code decides, the LLM synthesizes*. Everything that can be
deterministic (reading PDFs, searching, verifying quotes, caching) is ordinary code. The LLM only writes an answer from passages
the code gave it, and that answer is checked by code before it is shown: a statement whose
quote isn't on the cited page is removed.

This is also a learning project: it is built one feature at a time, with each design
decision written down in [ARCHITECTURE.md](ARCHITECTURE.md) and the feature designs.

## Status

| # | Feature | Status |
|---|---|---|
| 1 | PDF → pages (extraction, normalization, content-addressed ids) | Done ([LLD](docs/lld/feature-1-pdf-to-pages.md)) |
| 2 | Chunking (page slices with exact offsets) | Done ([design](docs/lld/feature-2-chunking.md)) |
| 3 | Keyword retrieval (BM25) | Done ([design](docs/lld/feature-3-bm25.md)) |
| 4 | Answer generation (OpenAI) | Done ([design](docs/lld/feature-4-answers.md)) |
| 5 | Answer verification | Done ([design](docs/lld/feature-5-verification.md)) |
| 6 | Coverage: questions the PDFs don't answer | Done; no gate, by measurement ([design](docs/lld/feature-6-coverage.md)) |
| 7 | Evaluation harness | Done ([design](docs/lld/feature-7-evaluation.md)) |
| 8 | Better search: 8 passages; embeddings tested and deferred | Done ([design](docs/lld/feature-8-search.md)) |
| 9 | Answer cache | Planned |

The full roadmap and known limitations are in [TODO.md](TODO.md).

## Getting started

Requires Python 3.11 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q
```

## Usage

Feature 1 turns a folder of PDFs into one record per physical page:

```bash
.venv/bin/python -m research_assistant.ingestion.ingest pdfs/            # writes data/
.venv/bin/python -m research_assistant.ingestion.ingest pdfs/ --out out/
```

It writes `documents.jsonl` (one line per PDF) and `pages.jsonl` (one line per page) and
prints a report of ingested documents, duplicates, failures and pages with no text.
Identical input always produces byte-identical output. Exit codes: `0` output written,
`1` no readable PDFs (existing output is kept), `2` input folder not found.

A page record looks like this (text shortened):

```json
{"doc_id": "f7a732e9…", "file_name": "03_report_front_matter.pdf", "page_label": "1", "page_number": 4, "text": "Executive summary\n…"}
```

`page_number` is the physical position in the file; `page_label` is the number printed on
the page. `doc_id` is the SHA-256 of the file's bytes. The PDFs in [pdfs/](pdfs/) are a
small synthetic test set (front-matter page labels, two columns, a scanned page, a
duplicate).

Feature 2 cuts pages into chunks (at most 250 words, always an exact slice of one page).
They are computed when needed, not stored; this command shows them:

```bash
.venv/bin/python -m research_assistant.retrieval.chunking data/                                  # summary
.venv/bin/python -m research_assistant.retrieval.chunking data/ --file 01_text_manual.pdf --page 1
```

Feature 3 finds the chunks that best match a question, by shared words (BM25). It shows where each
hit comes from and why it ranked there:

```bash
.venv/bin/python -m research_assistant.retrieval.search data/ "How many modules were inspected?"
```

Feature 4 answers a question from those chunks, using OpenAI. It needs an API key in the
`OPENAI_API_KEY` environment variable (set it in your shell profile, never in the code). The question
and the chunks found are sent to OpenAI; a question costs about $0.0001.

```bash
.venv/bin/python -m research_assistant.answering.ask data/ "How many modules were inspected?"
.venv/bin/python -m research_assistant.answering.ask data/ "How many modules were inspected?" --show-prompt
```

```
Quotes found on the cited pages. Check that they support the statements.

- 32 modules were inspected.
    "Modules inspected 32"
    01_text_manual.pdf, page 1 (label 1)
```

Feature 5 looks up every quote and shows the PDF's own lines. A real quote doesn't prove that the
statement is right, so read the two together.

`--show-prompt` prints exactly what would be sent, without sending it; it is free and needs no key.

Feature 7 measures search and answers on your own questions. A dataset is a folder with the questions, the expected
answers and the quotes that support them ([format](API.md#dataset-format)):

```bash
.venv/bin/python -m research_assistant.evaluation.retrieval <dataset> data/            # search scores, free
.venv/bin/python -m research_assistant.evaluation.answers <dataset> data/              # cost estimate, free
.venv/bin/python -m research_assistant.evaluation.answers <dataset> data/ --send       # asks OpenAI, saves the replies
.venv/bin/python -m research_assistant.evaluation.report <dataset> data/ <run> --grade # you grade, then the scores
```

On the first real documents (12 answerable questions, one run), 11 of the 12 claims shown were supported by their quote, but only 2
answers were complete, mostly because search missed some of the sources. Feature 8 now sends 8 passages instead of 5, which got
every source to the model for 6 questions instead of 4.

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md): the pipeline and project-wide decisions
- [docs/lld/](docs/lld/): designs of Features 1 to 8, and Feature 1's technical notes
- [API.md](API.md): module and CLI contracts
- [LEARNINGS.md](LEARNINGS.md): concepts learned while building it
- [TODO.md](TODO.md): roadmap, limitations and ideas

## License

[MIT](LICENSE)
