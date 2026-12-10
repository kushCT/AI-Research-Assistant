# Design: Feature 3, keyword retrieval (BM25)

**Status (2026-12-10).** Implemented in steps 3a (`tokenize`), 3b (`BM25Index`) and 3c (search
command, sample questions), each approved; Feature 3 approved 2026-12-10.
Code: [tokenization.py](../../research_assistant/retrieval/tokenization.py),
[search.py](../../research_assistant/retrieval/search.py). Decisions here are numbered F3-1, F3-2, …

## 1. What and why

Given a question, return the few chunks most likely to contain the answer. Feature 4 will send only
those to the LLM: a whole pile of PDFs is too large, too costly and too noisy. Retrieval is plain
code, so the same question on the same corpus always gives the same ranking.

## 2. How BM25 scores a chunk

For each distinct question term the chunk contains, add

```
idf(term) × count × (k1 + 1) / (count + k1 × (1 − b + b × length / average_length))
idf(term) = ln(1 + (N − n + 0.5) / (n + 0.5))      N chunks, n of them contain the term
```

- **Rare terms count more (`idf`).** With 13 chunks: 2.234 for a term in one chunk, 0.624 in seven,
  0.036 in all. Without the `1 +`, a term in more than half the chunks gets a negative weight, so
  matching it would lower the score. With it, idf is always above 0: it equals
  `ln((N + 1) / (n + 0.5))`, and `n ≤ N`.
- **Repeats help less each time (`k1`).** In a chunk of average length with `k1 = 1.5`, one
  occurrence multiplies idf by 1, two by 1.43, ten by 2.17, and never more than 2.5.
- **Long chunks are penalised (`b`).** They match more terms by accident. `b = 0` turns this off.

`length` counts search terms, after stopwords are removed.

**Example:** "How many modules were inspected?" on the sample PDFs. Terms: `many`, `modules`,
`inspected`.

| Chunk | Score | Points |
|---|---|---|
| `01` p.1, chunk 2 ("Modules inspected 32") | 4.20 | modules 2.37 + inspected 1.83 |
| `03` p.5 | 1.87 | inspected 1.87 |

Adding documents changes `N`, `n` and the average length, and so potentially every score. **Scores
only rank the hits of one question.** They are not a confidence, and a fixed cutoff would not keep
its meaning.

## 3. Search terms (F3-1)

Keyword search only matches equal terms, so chunks and questions go through the same `tokenize`:

| Step | `The manufacturer’s manual doesn’t cover 2.5kW units.` |
|---|---|
| `normalize_text` (as at ingest) | unchanged here; `ﬁ` would become `fi` |
| Unify apostrophes, lowercase | `the manufacturer's manual doesn't cover 2.5kw units.` |
| Expand contractions, drop possessive `'s` | `the manufacturer manual does not cover 2.5kw units.` |
| Extract numbers and words | `the manufacturer manual does not cover 2.5 kw units` |
| Drop stopwords | `manufacturer manual not cover 2.5 kw units` |

- **Negation is kept.** Contractions are expanded before words are extracted; otherwise `doesn't`
  becomes `doesn` + `t` and the "not" is lost. `not`, `no`, `never` and `without` are not stopwords.
  BM25 still doesn't *understand* negation: "reset" and "do not reset" can find the same chunks. What
  protects the meaning is that the LLM will read the original chunk text.
- **Stopwords** are a short English list (`STOPWORDS` in the code). In a small corpus idf can't be
  trusted to discount them: "how" is in one sample chunk, so it looked as important as "modules".
  Without the list, "What is the warranty period?" matched chunks on "is" and "the"; with it, it
  finds nothing, which is right.
- **`s` and `t` are not stopwords.** They were briefly, to hide leftovers of `manual's` and `don't`.
  Handling apostrophes properly made that unnecessary, and it had broken "Model S" and "T-5".
- **Numbers** keep their separators (`12.4`, `1,000`) and end where letters begin, so `25kW` and
  `25 kW` match. Identifiers split at hyphens: `SOL-TEST-014` → `sol`, `test`, `014`.

Terms are only for matching. `Page.text` and `Chunk.text` never change (F2-1).

**Measured** before implementing, with 19 questions written after reading the sample PDFs; "first"
means the right chunk ranked first:

| Terms | First |
|---|---|
| Split on spaces | 12/19 |
| Letters and digits, lowercase | 17/19 |
| … decimals kept whole | 17/19 |
| … decimals whole, minus stopwords | 18/19 |
| … decimals whole, plurals stripped, stopwords kept | 18/19 |

One question more or less proves little on a set this small. The implemented version scores 18/19.

## 4. The index

- **Our own BM25 (F3-2)**, about 60 lines, because understanding it is the point of this feature.
- **`k1 = 1.5`, `b = 0.75` (F3-3)**: common defaults. None of the 12 combinations tried on the sample
  questions did better. Feature 7 measured them on real PDFs: hardly any effect.
- **In-memory inverted index (F3-4)**: for each term, the chunks containing it and how often. A search
  visits only the chunks listed under the question's terms. It is rebuilt on each run and never changes
  after that. Measured on 10,010 chunks (the samples repeated): 1.9 s to build, 18 ms for a five-word
  question.
- **Results (F3-5)**: at most `top_k = 5` (8 since Feature 8), best first, ties in corpus order. A chunk sharing no term
  with the question is never scored, so it can't be returned; a question with no terms ("How is
  it?") returns `[]` without a special case. Question terms are added in sorted order, because
  adding floats in another order can change the last digit and flip a tie.
- **Overlapping chunks are all kept (F3-6).** The Feature 2 design suggested skipping a chunk that
  overlaps one already selected. Neighbours share about one line; the rest is different text. In the
  experiment without stopwords, "What are the limitations of the collection?" ranked the wrong chunk
  of `02` first and its neighbour, with the answer, second. Skipping it would have lost the answer.
- **No footer handling (F3-7).** Footer words are in nearly every chunk, so idf discounts them
  ("document": 0.11).

## 5. Replacing the engine later (F3-8)

This index is a learning implementation; millions of chunks would need something like Elasticsearch or
OpenSearch. The rest of the system should use only

```python
search(question: str, top_k: int = 5) -> list[SearchHit]   # SearchHit: chunk, score
```

1. Raw question in: each engine does its own tokenizing.
2. Our own types out: nothing specific to an engine leaves its module.
3. Building is separate: only startup code knows which engine is used.
4. `[]` means "nothing matched". A failed search must raise, or an outage would look like "not in
   your documents".

`explain()` (points per term) is specific to `BM25Index` and not part of this contract; that is why
`SearchHit` doesn't carry the points. There is no `Protocol` yet: with one implementation it would add
nothing. Add it with the second.

What this does not solve: per-user access needs a filter *inside* the search (filtering the top 5
afterwards can leave none); ingestion and `load_corpus` hold everything in memory; Python threads
limit throughput; and another engine will rank somewhat differently. The sample questions use only
`search()`, so they can be run against any engine.

## 6. Alternatives

- **`rank_bm25`, `bm25s`:** less code to write, but a dependency that hides the part to learn.
- **Elasticsearch / OpenSearch now:** a server to run, for 13 chunks.
- **Semantic search (embeddings):** finds synonyms, but needs an API and is weak on exact values.
  Feature 8, once Feature 7 can measure whether it helps.

## 7. Known limitations and deferred work (with triggers)

- **A shared word is not an answer.** "What is the battery capacity?" finds "System capacity 12.4 kW",
  although no PDF mentions a battery. An LLM could answer with that value, and the quote would pass
  verification. Feature 6 looked at this: a gate in code did more harm than good, and the
  model recognises such questions.
- **Synonyms:** "warranty" never finds "coverage". Feature 8.
- **Word forms:** "method" doesn't match "methods"; this is the one sample question not answered first.
  Trigger: Feature 7 shows it costs answers (it did; see Feature 8 in TODO).
- **Repeated passages** can fill the results: the same "Implementation note" is on five pages of `03`.
  Trigger: real PDFs do this.
- **Saving the index to disk.** Trigger: building it makes commands noticeably slow on the real PDFs.
- **Neighbouring chunks for the LLM:** not sent (decided in Feature 4, F4-6).
- **Tokenizing gaps:** words hyphenated across lines (`inspec-` / `tion`); `v1.2` gives `v1`, `2`; `.5`
  gives `5`; `dont` without an apostrophe; names that are stopwords ("IT", "Model A"). Trigger: real
  PDFs or questions contain them.
- **English only:** stopwords and contractions. Trigger: PDFs in other languages.

## 8. Tests (99 in Feature 3)

- `test_tokenization.py` (51): contractions, negation, possessives, numbers and units, identifiers,
  empty input, typed questions matching typeset text.
- `test_search.py` (25): scores worked out by hand; the three ideas of §2; `explain` adds up to the
  score; ties, `top_k`, overlapping neighbours; empty questions and indexes; the command. Six planted
  bugs (such as no length penalty, or ties reversed) were each caught.
- `test_search_questions.py` (23): the 19 sample questions have their answer in the top three, 18 of
  them first; three unanswerable ones find nothing. They catch regressions; they don't measure
  real quality, because they were written after reading the PDFs.
