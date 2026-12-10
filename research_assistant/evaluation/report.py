"""Grade a saved run by hand and report its scores (Feature 7). Free: no model is called.

    python -m research_assistant.evaluation.report <dataset folder> data/ <run.json> --grade
    python -m research_assistant.evaluation.report <dataset folder> data/ <run.json>

Code decides what it can: whether the system abstained, whether quotes are real, whether the cited
page is a listed one. A person decides what depends on meaning: whether a quote supports its claim,
and whether the answer is complete. Grades are saved next to the run, as <run>.grades.json.

Who caused a problem:
- An unsupported or false claim: generation. Whatever search found, the model should not have made it.
- No answer, or an incomplete one: generation if the model was sent every source, retrieval if it was
  sent none. Otherwise (some were sent, or our own quote check removed a claim) a person decides.
"""

import argparse
import json
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from research_assistant.answering.openai_client import cost_in_dollars
from research_assistant.answering.verification import VerifiedAnswer, VerifiedClaim, verify_answer
from research_assistant.evaluation.answers import Reply, load_run
from research_assistant.evaluation.dataset import Dataset, DatasetError, Question, load_dataset
from research_assistant.evaluation.retrieval import source_rank
from research_assistant.storage.corpus import CorpusError, load_corpus

SUPPORT = {"s": "supported", "u": "unsupported", "f": "false"}
CAUSES = {"r": "retrieval", "g": "generation", "v": "verification"}


@dataclass
class Grade:
    """A person's judgement of one answer. Empty until it is needed and given."""

    claims: dict[str, str] = field(default_factory=dict)   # claim_key -> a value of SUPPORT
    complete: bool | None = None
    cause: str | None = None   # of a missing or incomplete answer, where code can't tell


def claim_key(claim: VerifiedClaim) -> str:
    """Includes the evidence: the same statement can be supported by one quote and not by another."""
    return f"{claim.text} <- {_one_line(claim.evidence)}"


@dataclass(frozen=True)
class Item:
    """One question with everything needed to judge it. shown is what ask would display."""

    question: Question
    reply: Reply
    shown: VerifiedAnswer

    def sources_sent(self) -> list[bool]:
        return [source_rank(source, self.reply.passages) is not None for source in self.question.sources]

    def clear_cause(self) -> str | None:
        """Why something is missing from the answer, or None if a person has to decide."""
        sent = self.sources_sent()
        if self.shown.rejected or (any(sent) and not all(sent)):
            return None
        return "generation" if all(sent) else "retrieval"


def match_replies(dataset: Dataset, replies: Sequence[Reply]) -> list[Item]:
    """Pair each reply that has an answer with its question. Failed calls have nothing to judge."""
    questions = {question.id: question for question in dataset.questions}
    for reply in replies:
        if reply.question_id not in questions or questions[reply.question_id].text != reply.question:
            raise DatasetError(f"{reply.question_id}: the run was made with a different question.")
    return [Item(questions[reply.question_id], reply, verify_answer(reply.answer)) for reply in replies if reply.answer]


def find_problems(item: Item, grade: Grade) -> dict[str, str] | None:
    """Each problem with its cause; {} is a correct answer. None: a grade is still missing."""
    problems = {}
    for claim in item.shown.claims:
        mark = grade.claims.get(claim_key(claim))
        if mark is None:
            return None
        if mark != "supported":
            problems[f"{mark} claim"] = "generation"
    if item.question.sources:   # otherwise there is nothing the answer could lack
        if item.shown.claims and grade.complete is None:
            return None
        if not item.shown.claims or not grade.complete:
            cause = item.clear_cause() or grade.cause
            if cause is None:
                return None
            problems["incomplete" if item.shown.claims else "no answer"] = cause
    return problems


# ---- grading -----------------------------------------------------------------------------

def grade_item(item: Item, grade: Grade, ask: Callable[[str], str]) -> None:
    """Ask for whatever find_problems still needs."""
    question = item.question
    print(f"\n{'=' * 90}\n{question.id}: {question.text}\n\nEXPECTED: {question.expected_answer}")
    for note in question.notes:
        print(f"  note: {note}")
    print("\nANSWER:" if item.shown.claims else "\nANSWER: none was shown")
    for claim in item.shown.claims:
        chunk = claim.chunk
        print(f'\n- {claim.text}\n    "{_one_line(claim.evidence)}"\n    {chunk.file_name}, page {chunk.page_number}')
        if claim_key(claim) not in grade.claims:
            choice = _choose("  [s]upported by these words, [u]nsupported, or [f]alse? ", SUPPORT, ask)
            grade.claims[claim_key(claim)] = SUPPORT[choice]
    if not question.sources:
        return
    if item.shown.claims and grade.complete is None:
        grade.complete = _choose("\nDoes it contain everything important in EXPECTED? [y]es, [n]o: ", "yn", ask) == "y"
    if not (item.shown.claims and grade.complete) and not item.clear_cause() and grade.cause is None:
        print("\nSomething is missing. Was it in the text the model was sent?")
        for source, sent in zip(question.sources, item.sources_sent(), strict=True):
            print(f"  {'SENT    ' if sent else 'NOT SENT'} {_one_line(source.text)}")
        for claim in item.shown.rejected:
            print(f'  REMOVED BY OUR QUOTE CHECK: {claim.text} "{_one_line(claim.quote)}"')
        grade.cause = CAUSES[_choose("  It was not sent: [r]etrieval. It was sent but not used: [g]eneration. "
                                     "Our check removed it: [v]erification. ", CAUSES, ask)]


def _choose(prompt: str, options, ask: Callable[[str], str]) -> str:
    while True:
        choice = ask(prompt).strip().lower()
        if choice and choice in options:
            return choice


def _one_line(text: str) -> str:
    return " ".join(text.split())


def load_grades(path: Path) -> dict[str, Grade]:
    if not path.exists():
        return {}
    try:
        return {name: Grade(**data) for name, data in json.loads(path.read_text(encoding="utf-8")).items()}
    except (ValueError, TypeError, AttributeError) as e:
        raise DatasetError(f"{path} can't be read as grades ({e!r}).") from e


def save_grades(path: Path, grades: dict[str, Grade]) -> None:
    path.write_text(json.dumps({name: vars(grade) for name, grade in grades.items()}, indent=1, ensure_ascii=False),
                    encoding="utf-8")


# ---- the report --------------------------------------------------------------------------

def describe(items: Sequence[Item], grades: dict[str, Grade], replies: Sequence[Reply], total: int) -> str:
    problems = {item.question.id: find_problems(item, grades.get(item.question.id, Grade())) for item in items}
    lines = []
    for item in items:
        found = problems[item.question.id]
        verdict = ("not graded yet" if found is None else
                   ", ".join(f"{problem} ({cause})" for problem, cause in found.items()) or "correct")
        sent = item.sources_sent()
        detail = f"sources sent {sum(sent)}/{len(sent)}" if sent else "unanswerable"
        lines.append(f"  {item.question.id}  {verdict}  [{detail}, {len(item.shown.claims)} claims shown]")
    lines += [f"  {reply.question_id}  FAILED CALL: {reply.error}" for reply in replies if reply.error]
    if len(replies) < total:
        lines.append(f"  {total - len(replies)} questions were not asked")

    answerable = [item for item in items if item.question.sources]
    unanswerable = [item for item in items if not item.question.sources]
    graded = [item for item in answerable if problems[item.question.id] is not None]
    marks = Counter(mark for item in items for claim in item.shown.claims
                    if (mark := grades.get(item.question.id, Grade()).claims.get(claim_key(claim))))
    causes = Counter(f"{problem} ({cause})" for found in problems.values() for problem, cause in (found or {}).items())
    lines += ["", "ANSWERS",
              f"  Correct and complete: {sum(not problems[item.question.id] for item in graded)} of {len(graded)} graded "
              f"({len(answerable)} answerable)",
              f"  Unanswerable, correctly no claims: {sum(not item.shown.claims for item in unanswerable)} "
              f"of {len(unanswerable)}",
              f"  Claims: {marks['supported']} supported, {marks['unsupported']} unsupported, {marks['false']} false "
              f"(of {marks.total()} graded)",
              "  Questions with each problem: " + (", ".join(f"{name}: {n}" for name, n in sorted(causes.items())) or "none")]

    made = sum(len(item.reply.answer.claims) for item in items)
    confirmed = sum(len(item.shown.claims) for item in items)
    cited = [[(claim.chunk.doc_id, claim.chunk.page_number) for claim in item.shown.claims] for item in answerable]
    listed = [{(source.doc_id, source.page_number) for source in item.question.sources} for item in answerable]
    lines += ["", "CITATIONS (a page that is not listed can still be right: see whether its claim is supported)",
              f"  Quotes found on the cited page: {confirmed} of {made}; the others were removed",
              f"  Citations to a listed document and page: {sum(page in l for c, l in zip(cited, listed) for page in c)} "
              f"of {sum(map(len, cited))}",
              f"  Listed pages that were cited: {sum(len(l & set(c)) for c, l in zip(cited, listed))} "
              f"of {sum(map(len, listed))}"]

    tokens = sum(i.reply.answer.input_tokens for i in items), sum(i.reply.answer.output_tokens for i in items)
    lines += ["", "USAGE", f"  {tokens[0]} input + {tokens[1]} output tokens, about ${cost_in_dollars(*tokens):.4f}"
                           + (" (failed calls not included)" if len(items) < len(replies) else "")]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Grade a saved run by hand and report its scores.")
    parser.add_argument("dataset", type=Path, help="folder with questions.json and ground_truth.json")
    parser.add_argument("data", type=Path, help="folder with the ingested PDFs")
    parser.add_argument("run", type=Path, help="a file saved by evaluation.answers")
    parser.add_argument("--grade", action="store_true", help="ask for the grades that are still missing")
    args = parser.parse_args(argv)

    grades_path = args.run.with_suffix(".grades.json")
    try:
        dataset = load_dataset(args.dataset, load_corpus(args.data))
        conditions, replies = load_run(args.run)
        items = match_replies(dataset, replies)
        grades = load_grades(grades_path)
    except (CorpusError, DatasetError) as e:
        print(e, file=sys.stderr)
        return 1

    if args.grade:
        try:
            for item in items:
                grade = grades.setdefault(item.question.id, Grade())
                if find_problems(item, grade) is None:
                    grade_item(item, grade, input)
                    save_grades(grades_path, grades)
        except (EOFError, KeyboardInterrupt):
            print("\nStopped. Finished questions are saved; run the command again to continue.")
            grades = load_grades(grades_path)

    print(f"\n{conditions['dataset']}, run of {conditions['started']}, {conditions['request']['model']}, "
          f"commit {str(conditions['commit'])[:7]}{' with uncommitted changes' if conditions['uncommitted_changes'] else ''}\n")
    print(describe(items, grades, replies, total=len(dataset.questions)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
