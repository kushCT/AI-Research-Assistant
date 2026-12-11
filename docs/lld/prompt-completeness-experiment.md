# Experiment: asking the model for complete answers (rejected)

**Status (2026-12-12).** Two prompt changes were measured and rejected by rules fixed beforehand (F4-9, and a gentler
wording in §7, F4-10); the prompt is unchanged.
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
tests). Tried on 2026-12-12: see §7.

## 7. Second experiment: a gentler wording (F4-10, rejected)

**The change tested (prompt C).** Only the conditions, attached to the line that describes a claim:

```diff
- - text: one short sentence that answers the question
+ - text: one short sentence that answers the question, including any condition or exception that applies
```

**How it was measured.** The same saved passages, three rounds of C (45 answers). The control was the three saved rounds
of the current prompt from §3, which used the same passages, model and settings: half the cost, at the risk that the
model behaves differently on another day. The rule, fixed before any result, kept the four conditions of §3 and added
one aimed at the first experiment's failure: no more answerable questions left without a shown claim, over three rounds.
For completeness, C would have had to beat both graded rounds of the current prompt, because one answer of difference
was seen between days. Cost: $0.015 for the answers and about $0.004 for the live tests.

**Results.**

| Condition | Current prompt | Prompt C | Met? |
|---|---|---|---|
| Claims on unanswerable questions, 3 rounds | 0, 0, 0 | 0, 0, 0 | Yes |
| Answerable questions without a claim shown, 3 rounds | 1, 1, 1 (3) | 3, 1, 3 (7) | **No** |
| Live tests | 43 of 43 | 42 of 43 | **No** |
| Complete answers; unsupported or false claims | | not graded | (see below) |

| | Current prompt | Prompt C |
|---|---|---|
| Claims shown, per round | 17, 16, 18 | 13, 18, 12 |
| Claims removed by the quote check | 0, 0, 0 | 1, 0, 1 |
| Replies that weren't valid JSON | 0 | 0 |

**Grading was skipped.** Two conditions had already failed, so no grade could change the decision. The blind sheet was
prepared but not graded.

**What the replies show.**

- **The model still gave up more often.** Of the questions C left empty, all but one got no claim from the model at all;
  the other lost its only claim to the quote check. So the guess in §4 was wrong, or incomplete: not only "every fact",
  but asking for conditions at all made the model return nothing more often.
- **The same live test failed as in the first experiment.** The vague one-word question "evaluation" got no claim from
  either prompt that mentions conditions, and one from the current prompt. Twice with the same question looks like a
  pattern, not chance.
- **Both removed quotes ran across a word hyphenated at a line end** (`third-` / `party`). This is the deferred problem
  in the Feature 5 design (§6), again only with a prompt that isn't in use.

**Decision (F4-10).** The prompt stays as it was. Two wordings that ask for conditions both made the model answer less
often. More completeness is more likely to come from better search and more questions to measure it with than from
another prompt change on 12 questions.
