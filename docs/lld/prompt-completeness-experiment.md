# Experiment: asking the model for complete answers (rejected)

**Status (2026-12-12).** Measured and rejected by a rule fixed beforehand; the prompt is unchanged. Docs approved 2026-12-12.
Prompt: `INSTRUCTIONS` in [question_answering.py](../../research_assistant/answering/question_answering.py). Decision F4-9.

## 1. The problem

In the graded evaluation run with 8 passages (Feature 8), the model left out facts it had been sent in 4 answers: a
condition ("without a line number it won't work"), a required view, a second kind of notification. The prompt asks for
"one short sentence that answers the question" per claim and says nothing about conditions. Replies used 53–150 output
tokens of the 800 allowed, so length was a choice, not a limit.

## 2. The change tested

```diff
- - text: one short sentence that answers the question
+ - text: one sentence with one fact from the passages
  ...
+ Make a claim for every fact the question needs, including any condition, exception or limit that applies to it.
+ Leave out facts the question does not need.
```

## 3. How it was measured

- **Only the prompt differed.** Both prompts got the passages saved from the last evaluation run, so search couldn't
  change between them.
- **Three rounds.** Each prompt answered the 15 questions three times, taking turns, because replies vary. Code measured
  every round.
- **Blind grading.** One round of each was given to the user as "run X" and "run Y", assigned at random, in one
  document listing both answers under each question. The key was revealed after grading. The blinding wasn't perfect:
  the new prompt writes more one-fact claims, which shows.
- **Code can't grade completeness.** Checked first: whether the listed sources fall inside the lines a claim shows
  didn't match the user's earlier grades (complete answers covered 2 of 3 sources, an incomplete one 2 of 2).
- **The rule, fixed before any result:** keep the new prompt only if more answers are complete, there are no more
  unsupported or false claims, questions the documents don't answer get no claims in all three rounds, and all 43
  live tests pass.

## 4. Results

| Condition | Current prompt | New prompt | Met? |
|---|---|---|---|
| Answers correct and complete (of 12) | 2 | 3 | Yes |
| Unsupported or false claims | 2 unsupported, 1 false | 4 unsupported | **No** |
| Claims on unanswerable questions, 3 rounds | 0 | 0 | Yes |
| Live tests | 43 of 43 (Feature 8) | 42 of 43 | **No** |

Over the three rounds:

| | Current prompt | New prompt |
|---|---|---|
| Claims removed by the quote check | 0, 0, 0 | 2, 1, 3 |
| Answerable questions without a claim shown | 1, 1, 1 | 3, 4, 3 |
| Replies that weren't valid JSON | 0 | 1 |

The new prompt listed all three conditions for one question, its one clear win. But it gave up more often: a two-part
question that the documents answer only partly got no claim in any of its three rounds, against two supported claims
each time with the current prompt. And one fact per claim means more quotes, so more of them were removed or didn't
support their claim.

A guess, not measured: "a claim for every fact the question needs" together with "leave out facts it doesn't need" may
lead the model to return nothing when it can't cover every part.

## 5. Decision

- **The prompt stays as it was (F4-9).** The rule was fixed in advance, and the new prompt failed two of its four
  conditions. With 12 questions and one graded round, most differences are one or two questions, which is why the rule,
  not the impression, decides.

## 6. If it is tried again

A gentler change: only add "including any condition or exception that applies", without one fact per claim and without
"leave out". Measured the same way, with a cost estimate first. About $0.035 for this experiment (90 answers and the live
tests).
