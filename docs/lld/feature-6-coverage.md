# Design: Feature 6, coverage (why there is no gate)

**Status (2026-12-10).** Done in steps 6a (gate rejected, model tested on harder questions) and 6b (one sentence
added to the prompt), each approved; Feature 6 approved 2026-12-10.
Code: `INSTRUCTIONS` in [question_answering.py](../../research_assistant/answering/question_answering.py). Questions:
[sample_questions.py](../../tests/sample_questions.py). Decisions here are numbered F6-1, F6-2, …

## 1. The problem

"What is the battery capacity?" finds `System capacity 12.4 kW`, because both contain "capacity". No PDF mentions a
battery. If the model answered "12.4 kW", the quote would be real and would pass verification (Feature 5).

The plan was a *coverage gate*: before calling the model, code checks whether the question's words are in the
documents, and refuses if they aren't.

## 2. What a gate would do

Measured on 31 questions the sample PDFs answer (the 19 sample questions, and 12 reworded as a user might ask them)
and 13 they don't:

| Refuse when… | Good questions refused | Unanswerable ones caught |
|---|---|---|
| Search finds nothing (the existing rule, F4-5) | 0/31 | 1/13 |
| Any search term is missing from the documents | 19/31 | 13/13 |
| Half or more of the terms are missing | 12/31 | 9/13 |
| No passage found has half of the terms | 9/31 | 7/13 |
| The top search score is below 2 | 6/31 | 4/13 |
| The top search score is below 3 | 16/31 | 13/13 |

The rules that catch every unanswerable question refuse half or more of the good ones. The reason:

| Question | Missing | Answerable? |
|---|---|---|
| What do I do with a broken panel? | broken | Yes: the PDF says "damaged" |
| What is the panel's price? | price | No |

Code sees the same thing twice: one missing word. Telling them apart needs the meaning of the words.

## 3. What the model does (6a)

`gpt-6-luna`, through the normal prompt and verification:

| Questions | Result |
|---|---|
| 12 unanswerable ones that search finds passages for, 5 times each | No claim, 60 of 60 |
| 10 reworded ones whose passage search found | Right passage cited, 10 of 10 |
| 2 reworded ones whose passage search missed | No claim for one, **a false claim for the other** |

They include traps: "How many modules were replaced?", where the PDF says how many were *inspected*.

**The false claim.** For "How big is the solar installation?" the model wrote "The document does not specify the
installation's size", with a real quote. The manual says `System capacity 12.4 kW`, but shares no word with the
question, so search missed it. The model only knows its passages and spoke about the whole document. Verification
can't catch that: no quote can prove that something is absent.

## 4. The fix (6b)

One sentence in the instructions: *Never write a claim that says information is missing; return an empty list
instead.* `ask` then says "The passages that search found do not answer this question", which is true.

| | Before | After |
|---|---|---|
| That question, repeated | 2 false claims in 10 | 0 in 30 |
| All 41 live questions | not run as a set | 41 passed |

If the old rate was really 1 in 5, 30 clean tries by luck have a chance of about 0.1%; after the first 10 it was
still 11%. True negative answers still work: "Was any broken glass seen?" gives "No visible glass damage was
recorded".

## 5. Decisions

- **No gate based on words or scores (F6-1).** It would refuse good questions, and the user couldn't tell: they would
  be told that the documents don't cover something they do. It would save only about $0.0001 per question.
- **Code refuses only when search finds nothing (F6-2).** That needs no judgement: there is nothing to send.
- **Whether the passages answer the question is left to the model (F6-3),** because it depends on meaning. It is
  checked by tests, not guaranteed by code.
- **Absence is never a claim (F6-4).** It is an empty list, and `ask` words it as a fact about the passages found.

This changes an early project decision (no model call if key terms are missing). The principle stays: code makes
every decision it can make *reliably*.

## 6. Alternatives

- **A warning instead of a refusal** ("not in the documents: battery"): it would also appear for 19 of the 31 good
  questions, and warnings that are usually wrong get ignored.
- **A gate only for numbers and years** ("2019"), which have no synonyms: caught 2 of 13 and refused no good question.
  The model already handled both. Trigger: a false answer about a number that isn't in the documents.
- **Removing claims such as "does not specify" in code:** misses other wordings and could remove true claims.
- **Asking a second model whether the question is covered:** another cost and another guess. Reconsidered in
  Feature 7: not now.

## 7. Known limitations

- **No guarantee.** 60 of 60 is evidence for this model, this prompt and these PDFs. Run the live tests again after
  changing any of them.
- **The questions were written by someone who had read the PDFs,** and there are few.
- **An answer that search misses is still not given,** only reported honestly. Feature 8.

## 8. Tests (12 free and 19 paid added)

- `test_search_questions.py`: search finds the passage for the 10 reworded questions in its top three. The two known
  misses are tests as well, and will fail, as good news, when search finds them.
- `test_live_answers.py` (43, about $0.004 a run): the reworded questions must cite the right passage; the 12
  unanswerable ones and the two misses must give no claim. The two misses were added after the last full run.
