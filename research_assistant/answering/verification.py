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

# A quote may join a few places on the page. It is cut where a sentence or line ends, or at
# "..." / "…", and each part must pass the same checks as a whole quote.
_PART_BREAK = re.compile(r"(?<=[.!?])\s+|\s*\n\s*|\s*(?:\.\.\.|…)\s*")
MAX_PARTS = 3
MIN_PART_WORDS = 3   # shorter parts could build a false fact from fragments: "Model A:" + "3 kW"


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
    """The whole lines of text that contain the quote, or None if it can't be confirmed.

    The quote must be there exactly once; only spacing and line breaks may differ. If it is there
    twice, we can't know which place was meant, and we don't guess. Failing that, it may be made of
    up to MAX_PARTS parts that are each there exactly once, in the page's order; then every line
    from the first part to the last is returned, including whatever the quote skipped.
    """
    place = _find_once(quote, text) or _find_parts(quote, text)
    if place is None:
        return None
    start, end = place
    line_start = text.rfind("\n", 0, start) + 1   # rfind gives -1 on the first line, so this is 0
    line_end = text.find("\n", end)
    return text[line_start:line_end if line_end != -1 else len(text)]


def _find_once(quote: str, text: str) -> tuple[int, int] | None:
    """Where the quote is, if it is there exactly once without cutting a word or number.

    Models often start a quote mid-sentence with a capital ("The operator has to" for "…, the operator
    has to"). Only if the quote as written is nowhere in the text, its first letter may be a capital
    where the text's word is all lowercase: "MW" (megawatt) never matches "mW" (milliwatt).
    """
    places = _places(quote, text)
    quote = quote.lstrip()
    if not places and quote[:1].isupper():
        lowered = quote[0].lower() + quote[1:]
        places = [place for place in _places(lowered, text) if _word_at(text, place[0]).islower()]
    return places[0] if len(places) == 1 else None


def _places(quote: str, text: str) -> list[tuple[int, int]]:
    """Every place of the quote that doesn't cut a word or number. Only spacing may differ."""
    words = r"\s+".join(re.escape(word) for word in quote.split())
    if not words:
        return []
    # (?=...) matches without moving forward, so overlapping occurrences are all found.
    places = [match.span(1) for match in re.finditer(f"(?=({words}))", text)]
    units = [match.span() for match in _WORD_OR_NUMBER.finditer(text)]
    return [place for place in places if not _cuts_a_unit(place, units)]


def _word_at(text: str, start: int) -> str:
    match = _WORD_OR_NUMBER.match(text, start)
    return match.group() if match else ""


def _find_parts(quote: str, text: str) -> tuple[int, int] | None:
    """From the start of the first part to the end of the last, if every rule holds.

    Neighbouring pieces stay together as long as they are found together, so a quote is split
    into as few parts as possible.
    """
    pieces = [piece for piece in _PART_BREAK.split(quote) if piece.strip()]
    places, first = [], 0
    while first < len(pieces):
        place, last = _find_once(pieces[first], text), first + 1
        while place and last < len(pieces) and (longer := _find_once(" ".join(pieces[first:last + 1]), text)):
            place, last = longer, last + 1
        if place is None or len(" ".join(pieces[first:last]).split()) < MIN_PART_WORDS:
            return None
        places.append(place)
        first = last
    in_order = all(earlier[1] <= later[0] for earlier, later in zip(places, places[1:]))
    if not places or len(places) > MAX_PARTS or not in_order:
        return None
    return places[0][0], places[-1][1]


def _cuts_a_unit(place: tuple[int, int], units: list[tuple[int, int]]) -> bool:
    """Whether the place starts or ends in the middle of a word or number."""
    return any(start < edge < end for start, end in units for edge in place)
