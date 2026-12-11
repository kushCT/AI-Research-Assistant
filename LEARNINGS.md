# Learnings

Concepts learned while building this project, in the order we met them.

## Feature 1: PDF → pages

### A PDF is drawing instructions, not text
A Word file stores "here is a paragraph". A PDF stores instructions like
"use font F1, draw `Sol` at (72, 700), draw `ar panels` at (94, 700)". There are no
words, paragraphs or reading order, only glyphs at coordinates. **Text extraction
reconstructs text from glyph positions**, which is why it fails in predictable ways:

| Problem | Example | Effect on us |
|---|---|---|
| Multi-column layout | Columns interleaved line by line | Garbled sentences, worse search |
| Headers/footers | "Annual Report 2024" on every page | Noise in search results |
| Ligatures | "ﬁ" is one character | "file" doesn't match "ﬁle" (fixed by NFKC) |
| Hyphenation | "inter-\nnational" | Word split in two |
| Scanned pages | Page is a photo | No text at all → needs OCR |

**Lesson:** the quality ceiling of an AI system over documents is set at ingestion.
The model can't cite or reason about text we failed to extract.

### Unicode normalization (NFKC)
The same visible text can be different bytes: "ﬁ" vs "fi", a non-breaking space vs a
space, full-width "Ａ" vs "A". NFKC maps these "compatibility" characters to their
plain forms, so text that looks the same compares equal. Matters for search
(Feature 3) and for verifying quotes (Feature 5).

### Content-addressed identity
Identify a document by a hash of its bytes (SHA-256), not by its name. Same content →
same id, regardless of file name. Changed content → new id. Git uses this same idea for
every file and commit.

### Physical page vs printed page label
Page 45 of the file can be printed as "37" (front matter numbered i, ii, iii…). PDFs
can contain a page-label table that maps one to the other. A citation a human can
check needs the printed label; our internal identity uses the physical number.

### Determinism at the data layer
Sorted inputs, content hashes, fixed normalization rules, sorted JSON keys → running
ingestion twice gives byte-identical output (there's a test for it). This is the
foundation for the "no guessing" design: if the data layer isn't reproducible,
nothing above it can be.

### Exception translation at a module boundary
A module wrapping a library catches that library's exceptions and raises its own
(`PdfExtractionError`). Callers then depend on one type, not five, and swapping the
library doesn't touch them. Errors are part of a module's interface, like return types.
`raise New(...) from e` keeps the original exception as `__cause__`, so the traceback
still shows the root cause.

### Specific vs broad `except`
Catch specific exceptions when the handler makes a claim about what went wrong; a broad
catch would turn a bug in our code (e.g. a typo → `AttributeError`) into a false
diagnosis ("not a readable PDF"). Catch broadly only when the failure is contained,
no claim is made, and the causes can't be listed (one malformed page). Cost: a real
bug there looks like an empty page.

### Moving code can move the failure point
Hashing before parsing made `file_sha256` the first code to open each file, so an
`OSError` that `_open_reader` used to translate would now crash the run. When you
reorder steps, check which step now meets each failure first.

### Testing "something did NOT happen": monkeypatch, then fakes
To prove a duplicate is never extracted, we first wrapped the extract function with a call
counter via `monkeypatch`. Patch the name where it is *looked up*: `from x import f` copies
the name into the importing module, so you patch it there, not in `x`.
Write the test first and watch it fail on the old code: that proves it detects the bug.
After the Phase 1 restructure the same test needs no patching: a `FakeBackend` records
every path it was asked to open (`backend.opened`), and the test checks the duplicate
isn't in it. `monkeypatch` is still the tool for reaching *inside* a real library
(e.g. making pypdf's `extract_text` raise on page 2).

### Dependency injection and the composition root
A class receives its collaborators (`IngestPipeline(extractor, sink)`) instead of
creating them. Only `main()` decides which concrete classes are used: it is the
*composition root*. Benefits: tests pass fakes (no PDFs, no disk); a second backend or
store is a new class, not an edit. `Protocol` makes this cheap in Python: any object with
the right methods fits, no inheritance needed (structural typing). Cost: one more
indirection to follow when reading.

### Fakes vs mocks
A *fake* is a small working implementation (`ListSink` keeps pages in a list). A *mock*
records calls and asserts on them. Fakes test behaviour ("what ended up stored"); mocks
test interaction ("was `add` called 3 times") and break when the implementation is
refactored. Prefer fakes at boundaries you own.

### Golden (characterization) tests before a refactor
Before restructuring, save the current output (`tests/golden/`) and assert the new code
produces the same bytes. A refactor that changes behaviour fails immediately. It pins
*everything*, including bugs, so intended behaviour changes must update the golden files
on purpose, in a separate step.

### Context managers as a unit of work
`with sink.document(doc) as writer:` commits the document only if the block finishes;
if it raises, nothing is kept. `@contextmanager` turns a generator into this: code before
`yield` is setup, code after it runs only on a clean exit (unless wrapped in
`try/finally`). Nested `with` blocks exit in reverse order: the inner one first.

### Generators and laziness
`pages()` yields one page at a time, so a caller can process a 300-page PDF without
holding all pages. A generator's resources must stay open while it is consumed, which is
why pages are read inside the `with extractor.open(...)` block. Laziness only helps
end-to-end: the writer still buffers every page until the run ends. Streaming it to disk
was designed but deferred (see "Solve the problems you have").

### Publishing a file safely: write a temp file, then rename (Phase 2)
`open(path, "w")` empties the file the moment it opens, so a crash during the write
leaves neither the old file nor the new one (bug 3). Instead: write the complete new
content to a temp file **in the same folder**, then `os.replace(temp, path)`. A rename
only changes which file the name points to, and within one filesystem the OS does it in
one step: readers see the whole old file or the whole new one. `/tmp` may be another
filesystem, where a "rename" becomes copy + delete and is no longer atomic. Clean up the
temp file in `finally`, which also runs on Ctrl-C (but not on `kill -9`, so use a fixed
name the next run overwrites).
Atomic per file is not atomic per pair: two renames are two steps. A crash between them
mixes new and old, and the first rename can't be undone. A test pins that limitation, so
it is documented rather than assumed away.

### Lazy libraries move where errors appear (Phase 3, bug 6)
`PdfReader(path)` parses only the file's outer structure; the page list is parsed the first
time `reader.pages` is touched. So an error appears where the code *first asks*, not where
the file is damaged. Our `try` covered opening but not that first touch, so a broken page
list escaped as a raw `PdfReadError` and crashed the run. Fix: force the lazy work inside
the boundary (`_count_pages`) before handing anything out. Generalises to any lazy API
(ORM relations, generators, lazy imports): know when the real work happens.

### Silent failures are worse than crashes (Phase 3, AES)
Without `cryptography`, AES-256 crashed the run: loud, you investigate. AES-128 was
"ingested" with empty text and the report blamed OCR: silent, wrong data stored, and later
the assistant would answer "not in your documents" when it was. Same root cause, very
different risk. Rank fixes by how silent the failure is, not only by how often it happens.
Related: a crashed page and a blank page both have `text == ""`, but they are different
facts, so the report keeps them under different headings.

### Reproduce before fixing
Each Phase 3 fix started with the real CLI on an awkward input (broken `/Kids`, `B.PDF`,
AES files built with `cryptography` installed, then ingested without it), then a test that
failed for that exact reason, then the fix. A test that fails for the *right reason* proves
it can catch the bug; a test written after the fix might never have failed.

### Small things that bite
- `glob("*.pdf")` is case-sensitive even on macOS. `glob(case_sensitive=False)` exists only
  from Python 3.12; check the oldest supported version before using a new API.
- `pytest.mark.parametrize` runs one test body for several inputs (AES-128 and AES-256).
- Corruption tests assert the bytes they replace exist, or a generator change makes them
  silently test an undamaged file.
- Package extras: `pypdf[crypto]` installs pypdf plus the optional dependencies it lists
  under `crypto`.

### Solve the problems you have (Phase 2 re-evaluation)
The first Phase 2 plan had streaming, file-handle reading, truncation rollback, `fsync`,
a lock, a new exit code and memory benchmarks. Checking each against the code: one
real bug (bug 3), already-working rollback (buffering one document), and the rest solving
problems we haven't measured (memory) or don't have (concurrent runs, power cuts on
rebuildable output). Hidden cost: file-handle reading would have *created* a new bug
("pages after close") that needed its own guard. Ask of every safeguard: what problem does
it solve, do we have it, what happens without it, what's simpler, and what would make us
need it (the trigger). Write the trigger down when deferring.

### Result objects instead of exceptions or booleans
`run()` returns `Ingested | Duplicate | Failed` per file. Each carries exactly the data
for its case, and `match` makes the caller handle each one. With more than two outcomes
this beats `bool` + side lists. Raising `TypeError` on an unknown type stops a new
outcome being silently dropped.

### State that outlives a call
`kept` (doc_ids seen so far) first lived on the pipeline object, so a second `run()`
reported files as duplicates of themselves. Per-call state belongs in the call (a local
variable), not on the object.

### Long documents and the context window
A 300-page PDF is ~800,000 characters ≈ 200,000 tokens (≈ 4 chars/token for English).
A pile of such documents is millions of tokens: too large, too costly and too noisy to
send to an LLM with every question. Extraction scales fine (page by page); the reason
chunking and retrieval (Features 2–3) exist is to pick the few relevant pages.

## Feature 2: chunking

### Why chunk at all
Search scores a unit as a whole. If the unit is a page covering three topics, the one
sentence that answers the question is diluted by the other two, and the LLM has to read (and
may misquote) all of it. Smaller units match more sharply, but too small and they lose
context ("it is cleaned twice a year": what is "it"?). The size is a trade-off to *measure*
(Feature 7), not a constant to look up.

### Look at the data before choosing an algorithm
"Split at paragraphs" is the usual advice; our pages have no paragraph breaks at all
(pypdf emits visual lines only). Ten minutes of measuring ruled out the obvious design.

### Keep positions, don't rebuild text
A chunk is `page.text[start:end]`. Positions are computed once (`re.finditer` gives each
word's span) and text is only ever sliced out. Split-then-join looks equivalent but loses
blank lines and spaces; then quote verification compares against text that isn't on the
page. General rule: when two things must stay identical, derive one from the other instead
of reconstructing it.

### Overlap is a probability, not a guarantee
One line of overlap rescues a sentence that starts in the last line of a chunk. It does
nothing for a longer fact, and quote verification can't tell that an answer is incomplete,
only that its quotes are real. State exactly what a mechanism guarantees, including "only
if it fits the size budget".

### Property tests: check rules, not examples
Example tests pin cases you thought of. A property test generates many inputs (random
pages, fixed seed so failures reproduce) and checks rules that must hold for all of them:
exact slice, size limit, strictly increasing starts, every word covered. No library needed.
Prove it can fail: plant a bug (re-join lines, skip dropping the overlap) and watch it catch
it.

### Deterministic ids must name the whole thing
`chunk_id` includes `end`, not just `start`: changing the chunk size can keep a start and
change the text, and a cache keyed by the old id would then serve answers about text that
moved. An id should change whenever the thing it names changes.

### `splitlines()` splits on more than newlines
It also breaks on U+2028, U+0085 and others. JSONL written with `ensure_ascii=False` can
contain them raw inside strings, so `read_text().splitlines()` can cut a record in half.
Split on exactly the separator the writer used (`"\n"`).

### Validate at the boundary where data enters
`load_corpus` refuses files that disagree (the D-6 gap, hand edits) before chunking or search
sees them. One check at the door replaces defensive checks everywhere downstream.

## Feature 3: keyword search

### An inverted index is the index at the back of a book
Instead of reading every chunk for every question, store for each term the chunks containing it. A
search then touches only the chunks listed under its terms. Chunks that share no word are never
looked at, so "no match" needs no special case.

### BM25 is three corrections to counting words
Counting shared words is the naive score. BM25 corrects it: rare words say more (idf), the tenth
repeat says less than the second (`k1`), and long texts match by accident (`b`). Every part is
arithmetic you can check by hand, and `explain` shows it per term.

### Statistics need enough data
idf learns which words matter from the corpus. With 13 chunks, "how" was in one, so it looked as
informative as "modules". With thousands of chunks idf sorts this out mostly by itself; until then a
stopword list supplies what the data can't.

### Search quality starts with the terms
On our sample questions, changing how text is split moved the right chunk to first place far more
often (12 to 17 of 19) than any `k1`/`b` setting. Both sides must use the same function: if only
questions were changed, their terms would stop matching the chunks.

### Fix the cause, then remove the workaround
`s` and `t` became stopwords to hide the leftovers of `manual's` and `don't`. That dropped the
negation and broke "Model S". Expanding contractions fixed the cause, and the workaround was then
pure harm. After a proper fix, look for patches it made unnecessary.

### A score is not a confidence
BM25 ranks chunks for one question. Its scores depend on how many terms the question has and on the
whole corpus, so 4.2 for one question and 1.8 for another can't be compared. "Good enough to
answer?" is a different question (see Feature 6): "battery capacity" finds "System capacity 12.4 kW".

### Keep the seam small, skip the abstraction
To make an engine replaceable, what matters is what crosses the boundary: a raw question in, our own
types out, errors raised. That costs nothing today. An interface class with one implementation
would add code without adding freedom.

## Feature 4: answers from a language model

### A model predicts text; it doesn't look things up
A language model writes a likely continuation of its input. Asked about your PDFs without seeing them, it
still writes something that sounds right: a *hallucination*. **Grounding** means putting the source text in
the prompt and asking for answers from that text only. It makes inventing less likely, not impossible, which
is why code has to check the result.

### RAG is search plus a prompt
*Retrieval-augmented generation*: find the relevant passages, paste them above the question, send it. The
model isn't trained on the PDFs and remembers nothing between calls. Everything it knows about our documents
is in that one request, and `--show-prompt` shows it.

### When an answer is wrong, read the prompt first
If the right passage isn't in the prompt, search failed, and no prompt wording will fix it. If it is there,
look at the instructions or the model. This one check splits every problem in two.

### Structured output controls shape, not truth
A JSON schema guarantees that a reply has `text`, `source` and `quote`, and that `source` is a passage we
sent. `{"text": "64 modules", "source": 1, "quote": "Modules inspected 64"}` fits it perfectly and is false.

### Don't ask the model for what code already knows
Code knows which file and page each passage came from, so the model returns only a number. It can't misspell
a file name or invent a page that it never writes.

### "No answer" and "no reply" are different facts
An empty list of claims means the passages don't answer the question. A timeout means we don't know. If both
looked the same, an outage would be reported as "not in your documents". Same lesson as the AES PDFs: the
silent failure is the dangerous one.

### Tokens are the unit of cost
Text is billed in *tokens*, about four characters each in English, with output costing five times as much as
input here. Our sample questions averaged about 800 tokens in and 46 out, mostly passages. That is why we
send a few chunks, not documents.

### Compare models on your own questions
The local model, the cheap one and one costing ten times more were given the same 24 questions. The cheap one
was as good as the expensive one for this task. Include questions with no answer: a model that always answers
looks great without them.

### Testing code that calls a model
Most tests use a fake model or a fake server: free, fast and the same every time. They prove that *our* code
is right. Only a few tests call the real model; they cost money and can vary, so they run on request, after
changing the prompt, model or settings.

### One way to build it, two ways to use it
`--show-prompt` and the real call use the same `build_prompt` and `build_request`. A debugging view with its own
copy of the logic would sooner or later show something that isn't what is sent.

## Feature 5: checking the model's output

### Trust comes from a check, not from a better prompt
"Copy the quote character for character" is a request. Looking the quote up is a fact. Code that checks a
model's output from outside is called a *guardrail*. It works the same however the model behaves, and whichever
model it is.

### Ask the model for something that can be checked
We can't check "32 modules were inspected" with code, but we can check "these words are in passage 1". Requiring a
quote turns an uncheckable answer into a partly checkable one. Design the output for the check.

### Similar is not the same
`Modules inspected 33` is 95% identical to the truth and completely wrong. Fuzzy matching suits search, where
near is useful. It doesn't suit verification, where one digit or one "not" is the whole fact.

### Text search doesn't know about words
`2.4 kW` is "in" `12.4 kW`, and `can` is "in" `can't`. Whenever a substring match carries meaning, ask what
happens at its edges.

### A check needs bad inputs as well as good ones
Three of the four rules accepted all 43 real quotes, and so would a rule that accepts everything. Only the bad
quotes showed the difference. The same goes for tests: planting bugs showed a case the tests had missed.

### If code would have to guess, it should refuse
A quote found in two places, or one found in a passage the model didn't cite: code could pick one, and would
usually be right. But the reader couldn't tell when it wasn't.

### Say exactly what was checked
"Verified answer" would claim more than we know. "Quotes found on the cited pages" is what the code did, and it
tells the reader what is left for them to judge.

### Prefer the fix you can measure on what you already have (follow-up)
Asking the model for several quotes would have needed a prompt change, a new reply format and paid runs. Splitting a
rejected quote in code needed none of these, and could be checked on every saved reply at once: two claims came back,
28 didn't change.

### When a rule lets something be skipped, show what was skipped
A quote in two parts skips text, and the skipped sentence was a condition. Showing every line between the parts
keeps the reader from seeing less than the page says.

### A planted bug that changes nothing isn't a missing test
Checking parts before the whole quote "survived" the tests. It can't change a result: a part of a quote found once can
only be inside that one place. When a planted bug survives, first ask whether it can change any output at all.

### Loosen a rule only where the strict one found nothing (changed capital)
Counting "The pump" and "the pump" together would have made some accepted quotes ambiguous. Trying the lowercase spelling
only when the exact one found nothing makes the new rule unable to change an earlier result: the rescore showed 133 of
134 claims unchanged, and the one that changed was the one meant to.

### Forgive the model's habit, not every difference
Models capitalise the first word of a quote because it reads like a sentence. That is one letter, in one position, in one
direction. "Ignore case" would forgive much more, including `MW` for `mW`.

## Experiment: asking for complete answers (rejected)

### Grade without knowing which version wrote the answer
Knowing which answer comes from the new prompt invites seeing it as better. Labels assigned at random, revealed only after
grading, remove that. Style can still give it away, so judge only support and completeness.

### Change one thing, and keep everything else fixed
Both prompts got the same saved passages. Had search run again, a difference could have come from the passages.

### A stricter instruction can make the model refuse instead of comply
"A claim for every fact the question needs" produced one better answer and more empty ones: when it couldn't cover every
part, the model often returned nothing. Instructions interact; read the replies, not only the totals.

### A rule decided beforehand settles a close call
3 complete answers against 2 felt like progress. The rule, written before any result, also asked for no more unsupported
claims and passing live tests; the new prompt failed both, so it wasn't kept.

### Test your explanation of a failure, not only the fix (second experiment)
The first experiment's failure was blamed on "a claim for every fact". A gentler wording without it still left more
questions unanswered and failed the same live test. The explanation was a guess; the second experiment showed it was
wrong. Write such guesses down as guesses, so that a later result can correct them.

### Once a fixed rule has failed, stop measuring
Two conditions failed on what code measures, so grading 24 answers by hand could not change the decision. The work a
rule saves is part of its value.

## Feature 6: questions the documents don't answer

### Measure before you build, and be ready not to build
The gate was on the roadmap from the start and sounded obviously right. A small, free measurement showed that it
would refuse good questions. A feature you decide against, with the numbers written down, is a finished feature.

### Every filter makes two kinds of mistakes
It can let bad things through, or block good ones. "Catches 13 of 13" sounds perfect until you see "blocks 19 of 31".
Always ask for both numbers. (In AI evaluation: *false negatives* and *false positives*.)

### Give each decision to whoever can make it
"Is this quote on the page?" has an exact answer, so code decides. "Does 'broken' mean 'damaged' here?" depends on
meaning, so the model decides and we test how well. "Code decides" was always about *reliable* decisions.

### Test with other people's words
Our first questions used the PDFs' own words and made every rule look better than it was. On the reworded ones, the
strictest gate refused 12 of 12.

### Not finding something doesn't mean it isn't there
The model said "the document does not specify the size", but had only seen the passages search gave it. The honest
statement is about what was searched: "the passages that search found do not answer this".

### A prompt change is an experiment
You can't tell what a new sentence does by reading it. Measure before, change one thing, measure again, then re-run
everything else. Replies vary, so one try shows little: the old prompt was right 8 times out of 10, and 10 out of 10
could still have been luck. Thirty tries made that very unlikely.

## Feature 7: measuring quality

### Passing tests and good answers are different things
Every sample question passed. On real documents, 2 of 12 answers were correct and complete. Tests show that the code does what we
meant; an evaluation shows whether that is good enough.

### Saved replies let a fix be credited without new calls (update 2026-12-12)
After two quote-check fixes, the same saved replies were checked again and only the newly shown claims were graded: 2
of 12 complete became 4 (5 passages) and 3 (8 passages), at no cost. The run with fewer passages now scores higher, but
on questions whose sources both runs sent: that is the model varying between days, not a reason to send fewer.

### Every score hides something
For sources at ranks 1 and 8, MRR is a perfect 1.0 and Recall@5 is 0.5. MRR asks how soon the first useful passage
comes, recall asks how much of the evidence arrived. Before trusting a score, ask what could go wrong without changing it.

### Compare like with like
400-word chunks beat 150-word ones on Recall@5 (0.72 to 0.62), but five of them hold far more text. For the same number of
words, they are about equal (0.68 and 0.69).

### Find the broken step before fixing anything
When every source was sent, two answers were right and our own check removed the other two. When one was missing, no answer
was complete. Without that split we might have spent days on the prompt, which wasn't the main problem.

### A real quote can support a false claim
A quote check proves that the words are on the page. It doesn't prove what they are about: `Owned by the
maintenance team` may describe the tank, not the pump. That takes reading, so a person graded it.

### A strict check has a price
Our quote check stopped three quotes that weren't exact, and two of those claims looked right. Feature 6's lesson again: count
what a filter blocks by mistake as well as what it catches.

### Save the expensive, varying part
Replies cost money and differ each time; scoring is free and exact. Saving the replies separates the two, so a new
report or a changed check can be tried on the same replies.

### Small datasets find problems; they don't prove improvements
With 12 questions, one question moves a score by 0.08. And settings chosen because they suit these 12 questions may
suit no others (*overfitting*). Confirm a change on questions that weren't used to choose it.

## Feature 8: better search

### Test a prediction before building it
"Embeddings will fix search" sounded right and matched the diagnosis. Measured, no option improved the top 5. Testing cost
half a cent and an afternoon; building it first would have cost a feature.

### A threshold must not come from the result it judges
The rule "9 of 12" came from the local model's own score, so that model passed by construction. Set the bar before
looking, from what would be worth the cost, and then check that the result survives small changes.

### A result that disappears with small changes is probably chance
9 of 12 became 7 with a smaller model, 7 with another fusion constant and 5 with smaller chunks. A real effect shows up
in most variants, not in one.

### Fixing one step moves the bottleneck
With more passages, fewer answers failed because of search and more because the model left something out. The total
didn't change, but the next thing to work on did.

### Patterns you notice afterwards are hypotheses
Embeddings looked consistently better with more text. Since that was noticed after seeing the results, it is a
hypothesis to test on new questions, not a result.

## Looking ahead: keyword vs semantic search (Features 3 and 8)
**Keyword search (BM25)** scores text by shared words, weighting rare words more. Strong on
exact terms ("Q2 2025", part numbers, names); blind to synonyms ("maintenance" vs
"cleaned") and to small common words ("was").
**Semantic search** turns each chunk into an *embedding*, a list of ~1,500 numbers where
similar meaning points in a similar direction, and ranks by cosine similarity. Finds
paraphrases; weak on exact values ("Q2 2025" sits close to "Q3 2025").
**Hybrid** runs both and merges the rankings (e.g. Reciprocal Rank Fusion).
Neither resolves genuine ambiguity (a Forecast and an Actuals table both match): that is
decided by code, by showing the candidates, and helped by chunks that carry their heading.
Order in the roadmap: chunks first (F2), BM25 (F3), evaluation (F7), then embeddings (F8),
so their benefit is measured, not assumed.
