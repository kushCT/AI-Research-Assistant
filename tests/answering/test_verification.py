"""verify_answer: real quotes pass, anything else is rejected."""

import random
import re
from pathlib import Path

import pytest

from research_assistant.answering.question_answering import Answer, Claim
from research_assistant.answering.verification import VerifiedAnswer, VerifiedClaim, find_evidence, verify_answer
from research_assistant.common.models import Chunk
from research_assistant.retrieval.chunking import chunk_corpus
from research_assistant.storage.corpus import load_corpus

GOLDEN = Path(__file__).resolve().parents[1] / "golden"   # real ingest output of pdfs/

TEXT = """\
Inspection record
System capacity 12.4 kW
Modules inspected 32, all working
Do not begin work during rain, lightning,
or high winds. You can't reset the non-toxic
coolant unit. Output 5 mW; budget 1,000 EUR."""


def make_chunk(text: str, page_number: int = 1) -> Chunk:
    return Chunk(chunk_id=f"doc:{page_number}:0-{len(text)}", doc_id="doc", file_name="manual.pdf",
                 page_number=page_number, page_label=str(page_number), start=0, end=len(text), text=text)


# ---- quotes that are there ---------------------------------------------------------------

@pytest.mark.parametrize("quote, evidence", [
    ("System capacity 12.4 kW", "System capacity 12.4 kW"),
    ("  System  capacity\n12.4 kW ", "System capacity 12.4 kW"),           # other spacing
    ("rain, lightning, or high winds.",                                     # line break left out
     "Do not begin work during rain, lightning,\nor high winds. You can't reset the non-toxic"),
    (", all working", "Modules inspected 32, all working"),                 # starts with punctuation
    ("Inspection record", "Inspection record"),                             # first line
    ("budget 1,000 EUR.", "coolant unit. Output 5 mW; budget 1,000 EUR."),  # last line
])
def test_a_real_quote_gives_the_whole_lines_from_the_page(quote, evidence):
    assert find_evidence(quote, TEXT) == evidence


def test_whole_lines_show_what_a_short_quote_left_out():
    assert find_evidence("32", TEXT) == "Modules inspected 32, all working"
    assert find_evidence("begin work during rain", TEXT) == "Do not begin work during rain, lightning,"


# ---- quotes that are not -----------------------------------------------------------------

@pytest.mark.parametrize("quote", [
    "Battery capacity 10 kWh",              # invented
    "Modules inspected 33",                 # one digit changed
    "Do begin work during rain",            # "not" removed
    "System capacity 32",                   # joined from two places
    "Do not begin work ... high winds",     # shortened
    "Output 5 MW",                          # capitals matter: mega, not milli
    "12.4kW",                               # spacing may differ, but not disappear
    "System capacity 1 2.4 kW",             # ... or appear inside a number
    "System capacity 12x4 kW",
    "System capacity .* kW",                # a quote is text, not a search pattern
])
def test_a_quote_that_is_not_in_the_text_is_rejected(quote):
    assert find_evidence(quote, TEXT) is None


@pytest.mark.parametrize("quote", [
    "Modules inspected 3",       # from 32
    "2.4 kW",                    # from 12.4
    "4 kW",
    "System capacity 12",
    "System capacity 12.",
    "budget 1",                  # from 1,000
    "000 EUR",
    "You can",                   # from can't
    "toxic",                     # from non-toxic
    "ystem capacity",
])
def test_a_quote_that_cuts_a_word_or_number_is_rejected(quote):
    assert "".join(quote.split()) in "".join(TEXT.split())   # a plain text search would accept it
    assert find_evidence(quote, TEXT) is None


@pytest.mark.parametrize("quote, text", [
    ("Total 5", "Q1\nTotal 5\nQ2\nTotal 5"),
    ("no no", "no no no"),                  # the two places overlap
    ("", "some text"),
    (" \n", "some text"),
])
def test_a_quote_without_exactly_one_place_is_rejected(quote, text):
    assert find_evidence(quote, text) is None


def test_only_whole_matches_count_as_places():
    assert find_evidence("2.4 kW", "Old 12.4 kW\nNew 2.4 kW") == "New 2.4 kW"


# ---- many quotes from the real pages -----------------------------------------------------

def test_any_passage_of_a_real_page_passes_until_one_digit_or_letter_changes():
    rng = random.Random(5)
    chunks = chunk_corpus(load_corpus(GOLDEN).pages)
    for _ in range(300):
        text = rng.choice(chunks).text
        words = text.split()
        size = min(len(words), rng.randint(8, 30))   # long enough to be there only once
        start = rng.randint(0, len(words) - size)
        quote = " ".join(words[start:start + size])
        evidence = find_evidence(quote, text)
        assert evidence is not None and evidence in text
        assert quote in " ".join(evidence.split())

        position = rng.choice([m.start() for m in re.finditer(r"[a-z0-9]", quote)])
        changed = "7" if quote[position] != "7" else "8"
        assert find_evidence(quote[:position] + changed + quote[position + 1:], text) is None


# ---- whole answers -----------------------------------------------------------------------

def test_claims_are_sorted_into_verified_and_rejected():
    page_1, page_2 = make_chunk(TEXT), make_chunk("Panels are cleaned twice a year.", page_number=2)
    good = Claim("32 modules were inspected.", "Modules\ninspected 32", page_1)
    invented = Claim("The battery holds 10 kWh.", "Battery capacity 10 kWh", page_1)
    wrong_passage = Claim("The capacity is 12.4 kW.", "System capacity 12.4 kW", page_2)
    also_good = Claim("Twice a year.", "cleaned twice a year", page_2)

    answer = Answer((good, invented, wrong_passage, also_good), input_tokens=300, output_tokens=40)

    assert verify_answer(answer) == VerifiedAnswer(
        claims=(VerifiedClaim("32 modules were inspected.", "Modules inspected 32, all working", page_1),
                VerifiedClaim("Twice a year.", "Panels are cleaned twice a year.", page_2)),
        rejected=(invented, wrong_passage))


def test_an_answer_without_claims_has_nothing_to_verify_or_reject():
    assert verify_answer(Answer((), 300, 40)) == VerifiedAnswer(claims=(), rejected=())


def test_a_real_quote_does_not_prove_the_claim():
    """A known limit, kept visible: only the quote is checked, not whether it supports the claim."""
    claim = Claim("The battery capacity is 12.4 kW.", "System capacity 12.4 kW", make_chunk(TEXT))
    assert len(verify_answer(Answer((claim,), 300, 40)).claims) == 1
