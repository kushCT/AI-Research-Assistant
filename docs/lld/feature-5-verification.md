# Design: Feature 5, answer verification

**Status (2026-12-10).** Implemented in steps 5a (`verify_answer`) and 5b (`ask` shows only verified claims),
each approved; Feature 5 approved 2026-12-10. Follow-up (quotes in parts, §8, F5-7) approved 2026-12-12.
Code: [verification.py](../../research_assistant/answering/verification.py), used by
[ask.py](../../research_assistant/answering/ask.py). Decisions here are numbered F5-1, F5-2, …

## 1. What and why

The model returns claims, each with a passage number and a quote. Feature 4 guarantees that the passage
exists, not that the quote is in it: the model can cite the wrong passage or invent the words. Feature 5 looks
the quote up, with ordinary code: free, repeatable, and no second model to trust.

**What a verified quote proves:** these words are on that page. **What it doesn't prove:** that they support
the claim. "The battery capacity is 12.4 kW" passes with the quote `System capacity 12.4 kW`.

## 2. How a quote is checked

```
Answer ─► verify_answer ─► VerifiedAnswer ─► ask
            │                 claims:   text, evidence (the page's lines), chunk
            └ find_evidence   rejected: the claims whose quote failed
```

`find_evidence(quote, text)`, for each claim, in the text of the cited passage:

1. Find the quote's words in order, with any spacing or line breaks between them.
2. Drop matches that start or end in the middle of a word or number.
3. Exactly one match must be left.
4. Return the whole lines of the page that contain it.

| Quote from the model | Page | Result |
|---|---|---|
| `Modules\ninspected 32` | `Modules inspected 32` | Verified |
| `Modules inspected 33` | `Modules inspected 32` | Rejected: not there |
| `2.4 kW` | `12.4 kW` | Rejected: cuts a number |
| `You can` | `You can't reset …` | Rejected: cuts a word |
| `Total 5` | `Total 5` on two lines | Rejected: two places |

## 3. Choosing the rule

Compared before implementing, on the 43 quotes that two OpenAI models gave in the Feature 4 comparison, and on
bad quotes made by hand:

| Rule | Real quotes accepted | `Modules inspected 33` | `Modules inspected 3` (from 32) |
|---|---|---|---|
| Exact text | 32/43 | rejected | **accepted** |
| Ignore spacing | 43/43 | rejected | **accepted** |
| **Ignore spacing, whole words and numbers** | **43/43** | **rejected** | **rejected** |
| At least 90% similar | 43/43 | **accepted** | **accepted** |

Similarity also accepted a quote with "not" removed. It measures how many characters changed, and one
character can change the fact.

## 4. Decisions

- **Only spacing may differ (F5-1).** PDF line breaks have no meaning, and models often drop them. Capitals must
  match: `5 mW` and `5 MW` are different values. Words and numbers can't be cut, including at an apostrophe or
  hyphen (`can't`, `non-toxic`). The quote isn't passed through `normalize_text`: the model copies from text
  that already was.
- **Only the cited passage is searched (F5-2).** If the words are in another passage, the model's citation was
  wrong. Code doesn't repair it: that would hide the mistake.
- **The quote must be there exactly once (F5-3).** With two places, code would have to guess which was meant.
  This also does the job of a minimum length: 29% of the single words in the sample chunks are repeated in their
  chunk, but only 0.1% of three-word sequences.
- **The page's lines are shown, not the model's copy (F5-4).** A quote of `32` is shown as `Modules inspected 32`,
  and `begin work during rain` with the "Do not" before it. `VerifiedClaim` has no quote, only `evidence`, so the
  model's copy can't be shown by mistake. Cost: lines often start and end mid-sentence. Cutting at sentences would
  need code to guess where they end.
- **A failed claim is removed, the others stay (F5-5).** The number removed is always shown, because a removed
  statement may have been an important exception. If all fail, `ask` says so; that is not the same as "the
  passages do not answer this question". There is no retry: it costs money and may give another bad quote.
- **The label promises only what was checked (F5-6):** "Quotes found on the cited pages. Check that they support
  the statements."

## 5. Alternatives

- **Asking a second model whether the quote supports the claim:** could catch what this can't, but costs money
  and is itself a guess. Reconsidered in Feature 7: not now (its design, §8).
- **Letting the model return positions instead of a quote:** models count characters badly.

## 6. Known limitations and deferred work (with triggers)

- **A real quote that doesn't support the claim** passes (§1). Feature 6 tested one common cause, questions the
  documents don't cover: the model made no claims.
- **An incomplete answer** can't be noticed: only what the model said is checked.
- **A "not" on the line before** the quote isn't shown.
- **Real quotes can be rejected:** a word hyphenated across lines (`inspec-` / `tion`) that the model joins, a
  curly apostrophe it straightens, a changed capital, or part of an identifier (`TEST-014` from `SOL-TEST-014`).
  The sample PDFs have no line-end hyphens or curly apostrophes. Trigger: statements are removed for such a
  reason on real PDFs.
- **Numbers in a claim aren't compared with its evidence** ("64 modules" next to `Modules inspected 32`). All 14
  real claims with numbers were right. Trigger: one is wrong.
- **The removed statements can't be seen,** only their number. Trigger: one needs debugging.

## 7. Tests (39 new)

- `test_verification.py` (36): real, invented, changed, cut and repeated quotes; whole lines; whole answers. 300
  random passages of the sample pages each pass, and fail once one character is changed. Ten planted bugs were
  each caught; one of them only after a missing case was added. One test records the limit in §1.
- `test_ask.py` (3 new): a short quote, one false quote among good ones, only false quotes.
- `test_live_answers.py` now uses `verify_answer`. Run 2026-12-10: 24 passed, all 21 quotes verified, 19,241 input
  + 1,120 output tokens, about $0.0025.

## 8. Follow-up: quotes in parts (2026-12-12)

**The problem.** In the two evaluation runs on real documents (Feature 7), a true claim was removed twice because its
quote joined two places on the page: two sentences with one sentence between them, and two groups of lines with two
lines between them. Each part was on the page; the whole quote wasn't.

**The rule (F5-7).** If a quote isn't found as a whole (checked first, exactly as before), code cuts it at sentence ends,
line breaks and `...` / `…`. Neighbouring pieces are joined again as long as they are found together, so a quote has as
few parts as possible. It is accepted if:

- every part passes the rules of §4: there exactly once, whole words and numbers, only spacing may differ;
- the parts are in the page's order and don't overlap;
- there are at most 3 parts (`MAX_PARTS`), and each has at least 3 words (`MIN_PART_WORDS`).

Every line from the first part to the last is shown, including what the quote skipped. On the real page, the skipped
sentence was a condition ("If either one is not met, …"): hiding it would show the reader less than the page says.

| Quote, on an invented page | Result |
|---|---|
| Two sentences, one sentence skipped between them | Accepted; all three sentences are shown |
| `Model A:` + `3 kW`, from two table rows (a false value) | Rejected: a part is under 3 words |
| Two sentences in the reverse of the page's order | Rejected |
| Four parts | Rejected |

**Why code splits the quote, and the model isn't asked for several quotes.** Changing the prompt and the reply format
would also change the saved runs and the evaluation code, and need paid runs to test. Splitting in code needs no new
reply: it was measured on the saved ones, for free.

**Measured.** On the 30 claims of the two saved runs, the two removed claims are now shown and the other 28 show
exactly the same lines as before. The remaining two removed quotes are still rejected: one starts mid-sentence with a
changed capital (accepted since F5-8, §9), the other is a single word that is on its page twice.

**Limits.** Two real lines can still be put together to back a false claim, as one real line can (§1); showing the
whole span gives the reader the context. The minimum of 3 words is what keeps parts from being fragments: in the
sample chunks, only 0.1% of three-word sequences are repeated (F5-3).

**Tests (15 new):** the cases above, "..." and "…", overlapping parts, a part found twice, and a test that a quote found
whole is never treated as parts. Twelve bugs were planted: ten were caught at first; a test was added for one of the
misses, and the other made no difference (if a quote is found whole, each part can only be inside that one place).

## 9. Follow-up: a changed first capital (2026-12-12)

**The problem.** In a saved run on real documents, a true claim was removed because the model started its quote
mid-sentence with a capital: `The operator has to …` where the page says `…, the operator has to …` (invented example). Models do this
because a quote reads like the start of a sentence.

**The rule (F5-8).** The quote is first looked up exactly as before. Only if it is **nowhere** on the page, and its first
letter is a capital, code lowers that one letter and looks again. A place found this way counts only if the page's word
there is **all lowercase**, and the quote must still be there exactly once. Parts of a quote (§8) get the same rule.

| Quote, on an invented page | Result |
|---|---|
| `The operator has to log the tank level.` on `Before each shift, the operator has to log the tank level.` | Accepted; the page's line is shown |
| `MW output` on `mW output` | Rejected: `mW` isn't all lowercase (megawatt is not milliwatt) |
| `THE pump is serviced` on `the pump is serviced` | Rejected: only the first letter may change |
| `The pump` on a page with `the pump` twice | Rejected: still found twice |
| `The pump` on `the pump starts` / `The pump stops` | `The pump stops`: the spelling as written wins |
| `the pump` on `The pump` | Rejected: only a capital in the quote is forgiven |

**Why "only if it is nowhere".** Counting both spellings together would change quotes that were accepted before: a
capitalised quote found once could become ambiguous. Trying the lowercase spelling only when the exact one finds
nothing keeps every earlier result unchanged.

**Why "all lowercase" on the page.** Abbreviations and units differ by case (`MW`/`mW`, `US`/`us`). Lowering only the
first letter, and only toward a word that has no capital at all, forgives the model's sentence-start habit and nothing
else.

**Measured, for free.** All 134 saved claims were checked again: 133 show exactly what they showed before, and the
removed claim from the problem above is now shown.

**Tests (4 new, 8 cases):** the cases above, a quote with leading spaces, and a part of a quote that starts with a
capital. Eight bugs were planted: five were caught at first, a test was added for one miss (a quote starting with a
space skipped the lowercase look-up), and two can't change any result (counting both spellings once the exact one
found nothing; also trying the look-up for a quote that starts with a lowercase letter, which
lowering leaves unchanged).

**Still rejected.** Words hyphenated across lines (`third-` / `party`), curly apostrophes, and a capital anywhere but
the first letter. Hyphenated words removed 3 claims in the rejected prompt-experiment runs (F4-9), none with the prompt
in use: see TODO.
