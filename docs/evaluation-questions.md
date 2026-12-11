# Writing evaluation questions

A guide for whoever writes questions to test the research assistant. It needs no knowledge of the code. The examples
are invented; real questions about real documents stay outside this public repository.

## Why the way you write matters

The system finds passages by matching words. A question written while looking at a page tends to reuse that page's
words, and then the system finds the answer more easily than it would for a real user. Such a test makes search look
better than it is.

So, for every question:

1. **Start from a real task**, not from the document: something a person in that job would need to know.
2. **Write the question first, in your own words, with the document closed.**
3. Only then open the document and find the page that answers it.
4. If the document doesn't answer it, keep it: it may be a good "not answered" question (below).

Don't reword a question afterwards to fit the document's words. That is exactly the bias this guide avoids.

## Kinds of questions

For 10 questions, roughly:

| Kind | How many | What it is | Invented example |
|---|---|---|---|
| Direct | 4 | One fact or rule, possibly with a condition | "Do I have to log anything before starting a shift?" |
| Scenario | 2 | Apply a rule to a concrete case with your own numbers or dates | "The tank was last cleaned on 3 March and the rule says every 30 days. Is it overdue on 5 April?" |
| Across documents | 2 | The answer needs two documents, or they disagree | "Who has to approve a pump replacement, and how long does delivery take?" |
| Not answered | 2 | On topic, but the documents don't give the answer | "How many litres does the spare tank hold?" when only the main tank's size is given |

The best "not answered" questions have a **trap**: a nearby passage that looks like an answer but isn't (a different
tank's size, a number used as an example). Note the trap; it tells the grader what a wrong answer would look like.

## What makes a good question

- **One question, as a user would ask it.** A follow-up in the same sentence is fine ("and if not, where can I see it?").
- **Answerable from the documents alone.** No outside knowledge, no "in your opinion".
- **Not a bare yes or no** unless the answer has a condition: "Yes, but only if…" is a good answer to test.
- **No document titles or section numbers** in the question. Users don't know them.

## For each question, write down

- **The question**, exactly as you wrote it before opening the document.
- **Kind:** direct, scenario, across documents or not answered.
- **Expected answer:** what a complete, correct answer says, in a few sentences. Include conditions and exceptions;
  leave out what the question doesn't ask.
- **Sources** (not for "not answered"): for each fact in the expected answer, the file name, the page number as the PDF
  viewer shows it (first page is 1), and a **quote copied exactly** from that page. Pick the shortest sentence that
  proves the fact. The quote must appear only once on that page; if it appears twice, make it longer.
- **What is missing** (only for "not answered"): what the documents don't say.
- **Notes for the grader** (optional): traps, conflicts between documents, anything the answer must not claim.

## Before handing over

- Ask someone else to read your expected answers. A second reader catches an answer that expects more than its
  question asks.
- Don't run the questions through the system first. Questions chosen because the system fails, or succeeds, on them
  would no longer be a fair test.
