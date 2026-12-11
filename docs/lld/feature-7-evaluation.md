# Design: Feature 7, evaluation

**Status (2026-12-11).** Done in steps 7a (search scores), 7b (answer runs, grading, report), 7c (first real run) and
7d (docs), each approved; Feature 7 approved 2026-12-11.
Code: [research_assistant/evaluation/](../../research_assistant/evaluation/). Decisions here are numbered F7-1, F7-2, …

## 1. The problem

The sample questions were written by someone who had read the sample PDFs, and they check that nothing broke. They
don't say how good the answers are on real documents, or which part to improve. Feature 7 measures both:

- **Search:** are the passages that answer a question among those found?
- **Answers:** is each claim true, is the answer complete, and if not, which step is to blame?

## 2. How it works

```
dataset + ingested pages ─► retrieval.py (free) ─► search scores, for one or more settings
                         └► answers.py (paid) ─► saved run ─► report.py: a person grades ─► scores by cause
```

- **`dataset.py`** loads the questions, the expected answers and the quotes that support them (*sources*).
- **`retrieval.py`** runs the app's chunking and search, and finds the rank of each source.
- **`answers.py`** asks every question as `ask` would, and saves the replies. Without `--send` it only estimates the
  cost. The expected answers are never sent.
- **`report.py`** applies the app's quote check to the saved replies, asks a person for the grades that are missing, and
  prints the scores.

## 3. The scores

**Search.** Suppose a question needs two sources, found at ranks 1 and 8:

| Score | Meaning | Here |
|---|---|---|
| Recall@5 | Share of the sources in the top 5 | 0.5 |
| MRR | 1 / rank of the *first* source | 1.0 |
| all@5 | Is every source in the top 5? | No |
| Recall within N words | Like Recall@K, for as many top chunks as fit in N words | Depends on the chunk size |

MRR looks perfect although half of the answer is missing, so it is never read alone.

**Answers.**

| Question | Decided by |
|---|---|
| Did it make no claim when the documents don't answer? | Code |
| Are the quotes on the cited pages? Are those pages listed as sources? | Code |
| Do the words support the claim, or is it unsupported or false? | A person |
| Is everything important in the expected answer there? | A person |

**Causes.** An unsupported or false claim is always *generation*: whatever search found, the model shouldn't have made
it. For a missing or incomplete answer:

| What happened | Cause |
|---|---|
| Every source was sent | Generation |
| No source was sent | Retrieval |
| Only some were sent, or our quote check removed a claim | A person chooses retrieval, generation or verification |

## 4. Decisions

- **Code scores what has an exact answer; a person judges meaning (F7-1).** A second model as judge would itself have to
  be checked against a person's grades first.
- **Scores come from saved replies (F7-2).** The model's replies vary, and each costs money. A run stores the passages,
  replies, settings, prompt, model, PDF ids and Git commit, so scoring it again is free. A changed quote check can
  also be tried on old replies.
- **A source counts only if one chunk contains all of it (F7-3).** Half a quote may lack the important half. Every
  question has the same weight, however many sources it has.
- **Chunk sizes are compared for the same number of words (F7-4).** Five large chunks find more than five small ones
  partly by being larger.
- **A dataset that doesn't fit the PDFs is refused (F7-5):** a changed, missing or extra PDF, or a quote that isn't
  on its page exactly once. It wouldn't crash later; it would give wrong scores.
- **Evaluation uses the app, never the reverse (F7-6).** A test checks it. Real datasets and their runs stay outside
  this repository, which is public.

## 5. First results (baseline)

Four product documents (29 pages, 54 chunks) and 15 questions, 3 of which the documents don't answer. One run with
`gpt-6-luna`: 28,842 input and 1,006 output tokens, about $0.0034.

**Search**, for the 12 answerable questions:

| Chunk size (words) | Recall@5 | all@5 | MRR | Recall within 1,100 words |
|---|---|---|---|---|
| **250 (today)** | 0.61 | 4/12 | 0.84 | 0.59 |
| 60 | 0.41 | 1/12 | 0.56 | 0.70 |
| 150 | 0.62 | 4/12 | 0.80 | 0.69 |
| 400 | 0.72 | 4/12 | 0.78 | 0.68 |

Changing `k1`, `b` or the overlap moved Recall@5 by at most 0.04.

**Answers:**

| | Result |
|---|---|
| Correct and complete | **2 of 12** |
| Unanswerable questions with no claim | 3 of 3 |
| Claims shown: supported / unsupported / false | 11 / 0 / 1 |
| Quotes confirmed | 12 of 15; 3 claims removed |

| Were all sources sent? | Questions | Correct and complete | Otherwise |
|---|---|---|---|
| Yes | 4 | 2 | The quote check removed the only claim, twice |
| No | 8 | 0 | 6 incomplete (one of them with the false claim), 2 without an answer; all graded as retrieval |

**Update 2026-12-12, same saved replies.** The quote check now accepts quotes in parts (F5-7) and a changed first
capital (F5-8), so the two removed claims are shown. The user graded both supported, and both answers complete:
**4 of 12** correct and complete; claims 13 supported, 0 unsupported, 1 false; quotes confirmed 14 of 15. No answer is
incomplete because of the quote check any more. The figures above are kept as they were measured.

## 6. What we learned

- **Answers are mostly true but often incomplete, and search is the main reason.** Looking at five of the misses, the
  most common cause was wording: the PDFs use other words, or other forms of the same word, than the question.
- **The quote check removed two claims that looked right.** One quote began mid-sentence with a changed capital; the other joined
  two parts of a page. The third removed quote was a single word that occurs twice. All three follow the rules of Feature 5.
  Words split across lines, the expected problem, caused none.
- **A false claim passed the quote check.** An invented example of the same mistake: "The maintenance team owns the pump", quoting
  `Owned by the maintenance team`, which the page says about the *tank*. The quote is real; only a person noticed. No
  listed source had been sent for that question.
- **No setting was changed.** 150-word chunks look promising, but one question moves a score by 0.08, and the settings
  would be tuned to these 12 questions.

## 7. Known limitations

- **Few questions and one run.** This finds problems; it can't prove small improvements.
- **One person graded,** against expected answers that were written by an AI assistant and not reviewed by someone who
  knows the product. At least one expects more than its question asks.
- **One cause per missing answer.** In two or three of the questions graded as retrieval, the model also left out facts
  it had been sent. So better search won't necessarily complete all 8.
- **Only listed sources count.** The same fact elsewhere in the PDFs isn't recognised, so search can look worse than it is.

## 8. Alternatives

- **A second model as judge:** faster for many runs. There are only 12 graded claims and one false one, too few to
  tell whether a judge can be trusted. Trigger: grading by hand becomes the bottleneck.
- **Comparing answers with the expected text in code:** shared words don't show whether two sentences mean the same.
- **An evaluation library:** would hide the calculations this project is meant to teach; each is a few lines.

## 9. Tests (64, all free)

In [tests/evaluation/](../../tests/evaluation/), with a small invented dataset and a fake model. Scores are compared with values
worked out by hand. 38 bugs were planted; three were missed at first, and tests were added for them.
