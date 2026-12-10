# Design: Feature 2, pages → chunks

**Status (2026-12-09).** Implemented in steps 2a (corpus loader), 2b (`chunk_page`) and 2c
(`chunk_corpus` and the inspect command), each approved; Feature 2 approved 2026-12-09.
Code: [corpus.py](../../research_assistant/storage/corpus.py),
[chunking.py](../../research_assistant/retrieval/chunking.py), `Chunk` in
[models.py](../../research_assistant/common/models.py). Decisions here are numbered F2-1, F2-2, …

## 1. Why chunks

A page is the unit of *citation* (ARCHITECTURE D1), but it is often a poor unit of *search*. If a
page covers cleaning, inverter checks and safety rules, a question about cleaning scores the
whole page: the relevant sentence is diluted by the other topics, and the LLM then reads (and may
misquote) all of it. A **chunk** is a smaller piece that search ranks and the LLM reads.

The size is a trade-off in both directions. Too big: diluted scores, wasted tokens, noisy
citations. Too small: a chunk loses the context that says what it is about ("it is cleaned twice
a year": what is "it"?), and facts spanning two sentences get split. There is no correct size in
theory; Feature 7 will measure. Feature 2 provides a deterministic splitter with the size as a
parameter.

**What the pages look like (measured on `pdfs/`).** 12 pages of 0–471 words. pypdf outputs no blank
lines, so there are no paragraphs to split on; lines are visual lines (~110 characters, ~20 words)
broken mid-sentence; headings are plain lines with no marking.

## 2. The rule everything depends on

**A chunk is an exact slice of exactly one page: `chunk.text == page.text[chunk.start:chunk.end]`**
(F2-1). `start` and `end` are Python string offsets (characters, not bytes).

- Citations stay exact: one chunk, one page.
- Quotes are verified against one version of the text (Feature 5), not a cleaned-up copy.
- The chunker only chooses where to cut; it never writes text (Decision 0, determinism first).

The price: a fact that crosses a page break is split between two chunks.

To keep the rule true, positions are computed once from the original text and chunks are only cut
out of it. Nothing is split and re-joined: `"\n".join(lines)` would already lose blank lines.

## 3. Algorithm

`chunk_page(page, max_words=250, overlap_lines=1)`:

1. **Line units.** One pass over the words (`\S+` matches, with their positions). A unit ends at a
   line break or when it reaches `max_words` words (so a longer line is cut into pieces at word
   boundaries). A unit spans its first word's start to its last word's end. Lines without words
   make no unit.
2. **Packing.** Units are packed greedily into chunks of at most `max_words` words, **overlap
   included** (F2-2). Each chunk after the first may start with up to `overlap_lines` units from the
   end of the previous chunk, never the previous chunk's first unit; the oldest overlap units are
   dropped until the next new unit fits. The chunk is the slice from its first unit's start to its
   last unit's end.

A page that fits in `max_words` is one chunk: the whole page. Empty and whitespace-only pages give
no chunks (the page itself stays in `pages.jsonl`).

**Example** (`max_words=12`, `overlap_lines=1`):

```
L1 [0,38)   7 words  Panels should be cleaned twice a year.
L2 [39,64)  5 words  Use soft water; never use
L3 [65,95)  5 words  pressure washers on the glass.
L4 [96,125) 4 words  Inspect the inverter monthly.

chunk 1 = text[0:64]    L1 L2      12 words   the sentence starting in L2 is cut
chunk 2 = text[39:95]   (L2) L3    10 words   … and whole here, thanks to the overlap
chunk 3 = text[65:125]  (L3) L4     9 words
```

**Guarantees**, checked on every chunk of 300 generated pages (fixed seed): exact slice; 1 to
`max_words` words; no whitespace at the ends; starts and ends strictly increase within a page;
unique ids; every word in at least one chunk; same input, same chunks. Two planted bugs (never
dropping the overlap; re-joining lines) were confirmed to fail the test.

The "never the previous chunk's first unit" bound is implied today by the size limit (a chunk stops
because the next unit did not fit, so all of it plus that unit can't fit either). It is kept
explicit because a second stopping rule, such as a character limit, would make it necessary.

## 4. What overlap does and doesn't do

With `overlap_lines = L`, a sentence that starts in the last `L` lines of a chunk and fits the
budget is whole in the next chunk. That is all. In particular:

- A sentence that starts earlier is cut in both chunks.
- A fact longer than the overlap (a five-line procedure) is split. Quote verification won't notice:
  it checks that quotes are verbatim, not that the answer is complete. Giving the LLM the
  neighbouring chunk was left to Feature 4, which doesn't (F4-6).
- The pieces of a line longer than `max_words` never overlap (a 250-word piece can't fit beside
  another), so such lines are cut every `max_words` words wherever that falls.
- Overlap repeats text, so two neighbouring chunks can match the same question. Feature 3 keeps
  both: skipping one to save a repeated line could lose the answer (F3-6).

## 5. Data and storage

`Chunk` (frozen, in `models.py`): `chunk_id`, `doc_id`, `file_name`, `page_number`, `page_label`,
`start`, `end`, `text`. Like `Page`, it carries its identity fields, so it can be cited without a
lookup.

`chunk_id = f"{doc_id}:{page_number}:{start}-{end}"` (F2-3). Deterministic, and it names the exact
text for a given PDF and extractor version. `end` is included because changing `max_words` can keep
a chunk's start but change its end; with `start` alone, the same id would name different text, and
the Feature 9 cache could return answers based on text that is no longer there.

**Chunks are computed in memory, not stored** (F2-4). Chunking is pure and takes milliseconds, so a
file would only add a second output to keep consistent and stale chunks after a parameter change.
To look at chunks: `python -m research_assistant.retrieval.chunking data/ [--file X [--page N]]`.

## 6. Loading the corpus

Feature 2 is the first reader of `documents.jsonl` and `pages.jsonl`, so `load_corpus` checks that
they agree before returning anything (F2-5). It raises `CorpusError` ("… Re-run ingest to rebuild
the output.") if: a file is missing; a line isn't JSON with exactly the record's fields; there are
no documents; a document is listed twice; a page's document is missing or has a different file
name; or a document's pages aren't exactly 1…`num_pages` in order. This detects the two-file gap
(LLD D-6), tested by making the writer's second replacement fail and then loading.

Records are split on `"\n"` only: the writer uses `ensure_ascii=False`, so characters such as U+2028
appear raw inside JSON strings, and `str.splitlines()` would cut a record there. Field types aren't
checked; only our writer produces these files.

## 7. Alternatives

- **One chunk per page:** no logic, but relies on short pages; on a real 800-word page the dilution
  problem returns. Useful later as a baseline to measure against.
- **Fixed word windows:** cut anywhere, including between a number and its label.
- **Sentence windows:** best-looking boundaries, but simple splitters fail on "Rev. 1.2", "e.g.",
  "2.5 kW", and NLP libraries are heavy.
- **Section-based (headings):** best boundaries; needs heading detection, deferred.
- **Semantic chunking (embeddings):** not deterministic, needs an API; Feature 8 at most.
- **Chunks across page breaks:** breaks F2-1.
- **LangChain / LlamaIndex splitters:** large dependencies, and they strip and re-join whitespace,
  so their chunks are not exact slices.
- **Token counts (`tiktoken`):** words (~0.75 per token) are enough for a size limit. Feature 4
  didn't need them either: OpenAI reports the tokens used with each reply.

## 8. Known limitations and deferred work (with triggers)

- **Headings and tables** (TODO): a chunk can lose its heading. Seen in real output: chunk 2 of `01`
  starts with cleaning instructions, but "4. Cleaning and maintenance" is only in chunk 1. A cut can
  also separate a table's header row from its values. Deferred until we know whether the real PDFs
  have them. Adding headings later needs no data migration: a new field, with the quotable text
  unchanged.
- **Word-level overlap inside long lines.** Trigger: a real PDF that extracts whole paragraphs as
  single lines.
- **Languages without spaces** (Chinese, Japanese): a whole line counts as one word, so `max_words`
  never limits it. Needs a character limit. Trigger: such PDFs.
- **Line-end hyphens** ("inspec-\ntion") can fall across a cut. Feature 3 doesn't re-join them
  either (deferred there).
- **`chunks.jsonl`.** Trigger: something needs chunk text without the pages.
- Offsets count Python characters; a JavaScript UI counts some characters (emoji) differently.
- Changing `max_words` or `overlap_lines` changes every chunk id, so they are part of the corpus
  version from Feature 3 on.

## 9. Tests (42 in Feature 2)

- `test_corpus.py` (16): loads the golden output; round trip through the writer; U+2028 inside text;
  missing files; bad JSON and wrong fields (file and line named); no documents; duplicate document;
  unknown document; mismatched file name; five broken page sequences; the LLD D-6 gap end to end.
- `test_chunking.py` (26): the worked example; metadata and id; small page = whole page; empty and
  whitespace-only pages; inner whitespace kept, outer whitespace excluded; overlap counted and
  dropped when it doesn't fit; overlap 0 and 2; long lines; invalid parameters; the generated-pages
  guarantees; `chunk_corpus`; the inspect command (summary, one page, settings, errors, usage).
