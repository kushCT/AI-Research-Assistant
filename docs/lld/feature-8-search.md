# Design: Feature 8, better search (8 passages; embeddings tested and deferred)

**Status (2026-12-11).** Step 1 (8 passages) and the docs approved; Feature 8 approved 2026-12-11.
Code: `DEFAULT_TOP_K` in [search.py](../../research_assistant/retrieval/search.py). Decisions here are numbered F8-1, F8-2, …

## 1. The problem

Feature 7's first run on real documents: only 2 of 12 answers were correct and complete. In 8 of the 12, at least one
source never reached the model. Five of those misses were inspected, and the most common cause was wording: the question
and the page say the same thing in other words ("out of date" and "may lag"), or in other forms of a word ("owns" and "own").

## 2. The options tested

All local and free except the OpenAI embeddings, which cost about $0.005 for both models.

- **Word forms (*stemming*):** cut words to a common stem, so "owns" and "own" both become `own`. Snowball stemmer.
- **Embeddings:** a model turns a text into a vector, a list of numbers, so that texts with similar meaning point in
  similar directions. The chunks closest to the question's vector are found, with no shared word needed. Tried: two
  local models (`bge-small`, `bge-base`) and OpenAI's `text-embedding-3-small` and `-large`.
- **Combining two rankings (*Reciprocal Rank Fusion*):** each list gives a chunk `1 / (60 + rank)` points. Only ranks
  are used, because BM25 scores and vector similarities can't be compared.
- **More passages:** send the top 8 instead of the top 5.

## 3. Results

Questions whose sources were *all* in the top 8 (of 12), with 250-word chunks:

| Embedding model | Alone | With BM25 | With BM25 and word forms |
|---|---|---|---|
| None (BM25 only) | – | 6 | 4 |
| Local `bge-base` | 6 | 7 | **9** |
| OpenAI small | 4 | 5 | 4 |
| OpenAI large | 7 | 6 | 5 |

The rule, set before the paid comparison, was 9 of 12. It came from the local model's own result, so that model passed
by construction. The 9 fell to 7 with the smaller local model, to 7 with 20 instead of 60 in the rank formula, and to 5
with 150-word chunks; two of its questions had a source at exactly rank 8. A real improvement should survive such
changes, so this was treated as chance.

Two patterns were consistent, but were noticed only after seeing the results, so they still need confirming:
- For the same amount of text (about 2,200 words), every combination with embeddings found more sources than BM25 alone.
- Every embedding model found the two sample answers that BM25 misses.

## 4. Decisions

- **Send 8 passages (F8-1).** Free to build: one number. Questions with every source sent went from 4 to 6 of 12, and
  a graded answer run had fewer problems caused by search (8 to 5). False or unsupported claims stayed at one,
  questions the documents don't answer still got no claims (3 of 3, and all 43 live tests passed). It adds about
  $0.0001 per question (about 2,900 input tokens instead of 1,900).
- **No embeddings and no word forms yet (F8-2).** Embeddings didn't pass a fair test, and word forms alone made the top 8
  worse (6 to 4). Both are reconsidered on new questions, with the comparison fixed in advance (§6).
- **The evaluation reports what is sent (F8-3).** "All sources sent" is now counted in the top 8, and chunk sizes are
  compared within 1,750 words, about what 8 chunks of 250 words hold. Recall@5 is still shown, so older results can be
  compared.

## 5. What the answer run showed

The answer score didn't move: 2 of 12 correct and complete in both runs, but not the same two. What changed is the
cause of the failures:

| Cause | 5 passages | 8 passages |
|---|---|---|
| Retrieval | 8 | 5 |
| Generation | 1 | 5 |
| Verification | 2 | 1 |

**Update 2026-12-12, same saved replies.** After the quote check learned to accept quotes in parts (F5-7) and a changed
first capital (F5-8), the three claims it had removed are shown, and the user graded all three supported and their
answers complete. Now: **4 of 12** complete with 5 passages, **3 of 12** with 8; verification causes 0 in both, retrieval
8 and 5, generation 1 and 5. The 5-passage run is not better: the two questions it now gets right had all their sources
sent in both runs, and the model answered them less completely on the second day. With 12 questions and one run each, a
difference of one answer is within that variation. The reason for 8 passages, sources sent more often, still holds.

The model now more often had every source and still left a condition out, or wrote one unsupported claim. And twice in
two runs, a true claim was removed because its quote joined two places on the page. Those are the next problems, and
they are not search problems.

Only one improvement can be credited to the change: an answer that was missing its second half got the source it
needed. The model quotes differently from run to run, so one run each can't show more.

## 6. The fair test still to do

On 5 to 10 new questions that were not used to choose anything here: 150-word chunks, about 2,200 words of passages, BM25
alone against BM25 combined with OpenAI's small embedding model. Embeddings are built only if they clearly win.
Building them would add: vectors saved next to the data and recomputed only for changed text, the same
`search(question, top_k)` method (ARCHITECTURE D10), and an error, not a silent fallback to BM25, if the embedding call
fails. Search would then always return something, so the "no passage shares a search term" refusal (F6-2) would end.

**The rule, fixed 2026-12-12 before any new question was written.** On 10 held-out questions (written by the guide
[evaluation-questions.md](../evaluation-questions.md), kept in a separate private folder), embeddings are built only if
"every source within the passages sent" improves by **at least 2 questions**, and **no question loses** a source that
BM25 alone sent. The 15 old questions are reported alongside but don't decide: every setting so far was chosen on them.

## 7. Known limitations

- **12 questions and one run per setting.** The decision rests mostly on the free search scores.
- **8 passages is 15% of these PDFs.** With many more documents, the share found in the top 8 will probably fall.
- **More text to read.** No harm was seen, but a model can overlook a fact in a longer prompt.

## 8. Tests

Five existing tests changed for the new default; 359 pass, and all 43 live tests pass with 8 passages. The experiments
ran outside the repository, with the real PDFs.
