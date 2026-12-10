"""Check that each quote really is in the passage the model cited (Feature 5). No model involved.

A verified quote proves that the words are on the page. It does NOT prove that they support the
claim: "The battery capacity is 12.4 kW" passes with the quote "System capacity 12.4 kW".
"""

import re
from dataclasses import dataclass

from research_assistant.answering.question_answering import Answer, Claim
from research_assistant.common.models import Chunk

# Units a quote may not cut: "12.4" to "2.4", "can't" to "can", "non-toxic" to "toxic".
_WORD_OR_NUMBER = re.compile(r"\w+(?:[-'’]\w+|[.,]\d+)*")


@dataclass(frozen=True)
class VerifiedClaim:
    text: str       # the model's words
    evidence: str   # the page's words: the whole lines that contain the quote
    chunk: Chunk    # gives the file and page


@dataclass(frozen=True)
class VerifiedAnswer:
    """Nothing in either tuple means: the model made no claims."""

    claims: tuple[VerifiedClaim, ...]
    rejected: tuple[Claim, ...]   # their quotes could not be confirmed; not to be shown as answers


def verify_answer(answer: Answer) -> VerifiedAnswer:
    """Sort the claims into verified and rejected, each in the model's order."""
    verified, rejected = [], []
    for claim in answer.claims:
        evidence = find_evidence(claim.quote, claim.chunk.text)
        if evidence is None:
            rejected.append(claim)
        else:
            verified.append(VerifiedClaim(claim.text, evidence, claim.chunk))
    return VerifiedAnswer(tuple(verified), tuple(rejected))


def find_evidence(quote: str, text: str) -> str | None:
    """The whole lines of text that contain the quote, or None if it isn't there exactly once.

    Only spacing and line breaks may differ. If the quote is there twice, we can't know which
    place was meant, and we don't guess.
    """
    words = r"\s+".join(re.escape(word) for word in quote.split())
    # (?=...) matches without moving forward, so overlapping occurrences are all found.
    places = [match.span(1) for match in re.finditer(f"(?=({words}))", text)]
    units = [match.span() for match in _WORD_OR_NUMBER.finditer(text)]
    places = [place for place in places if not _cuts_a_unit(place, units)]
    if len(places) != 1:
        return None
    start, end = places[0]
    line_start = text.rfind("\n", 0, start) + 1   # rfind gives -1 on the first line, so this is 0
    line_end = text.find("\n", end)
    return text[line_start:line_end if line_end != -1 else len(text)]


def _cuts_a_unit(place: tuple[int, int], units: list[tuple[int, int]]) -> bool:
    """Whether the place starts or ends in the middle of a word or number."""
    return any(start < edge < end for start, end in units for edge in place)
