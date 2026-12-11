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
    "Do not begin work ... high winds",     # in two parts, but "high winds" is under 3 words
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


# ---- quotes joined from several places on the page ---------------------------------------

PAGE = """\
Model A: 5 kW
Model B: 3 kW
An edit icon appears when you hover.
You can only use it if the field is editable. The column must match the view.
If either one is not met, the icon is greyed out.
Role permissions apply on top of this."""
LINES = PAGE.split("\n")


@pytest.mark.parametrize("quote, first, last", [
    # two sentences, with one sentence between them on the page
    ("You can only use it if the field is editable. Role permissions apply on top of this.", 3, 5),
    # two lines, with two lines between them
    ("An edit icon appears when you hover.\nIf either one is not met, the icon is greyed out.", 2, 4),
    # marked as shortened, with "..." or "…"
    ("You can only use it if the field is editable ... the icon is greyed out.", 3, 4),
    ("An edit icon appears… The column must match the view.", 2, 3),
    # three parts
    ("Model A: 5 kW\nAn edit icon appears when you hover.\nRole permissions apply on top of this.", 0, 5),
    # four pieces, but the first three are next to each other on the page, so only two parts
    ("An edit icon appears when you hover. You can only use it if the field is editable. "
     "The column must match the view. Role permissions apply on top of this.", 2, 5),
])
def test_a_quote_in_parts_shows_every_line_from_the_first_part_to_the_last(quote, first, last):
    # including what the quote skipped: here the condition "If either one is not met"
    assert find_evidence(quote, PAGE) == "\n".join(LINES[first:last + 1])


@pytest.mark.parametrize("quote", [
    "Model A:\n3 kW",                                          # "3 kW" is under 3 words: a false value
    "Role permissions apply on top of this. An edit icon appears when you hover.",   # not in page order
    "You can only use it if the field is editable. You can only use it",           # parts overlap
    "You can only use it if the field is editable. The icon is red.",               # one part is not there
    "You can only use it if the field is edit. Role permissions apply on top of this.",  # cuts a word
    "Model A: 5 kW\nAn edit icon appears when you hover.\nThe column must match the view.\n"
    "Role permissions apply on top of this.",                                       # 4 parts
])
def test_a_quote_in_parts_is_rejected_unless_every_rule_holds(quote):
    assert find_evidence(quote, PAGE) is None


def test_every_part_must_be_on_the_page_exactly_once():
    page = ("The pump is serviced yearly.\nCheck the seals.\nThe pump is serviced yearly.\nCheck the hoses.\n"
            "Filters are changed monthly.")
    assert find_evidence("The pump is serviced yearly. Filters are changed monthly.", page) is None


def test_a_quote_found_whole_is_never_treated_as_parts():
    # the old rule decides first, so everything it accepted is shown exactly as before
    assert find_evidence("Model A: 5 kW\nModel B: 3 kW", PAGE) == "Model A: 5 kW\nModel B: 3 kW"
    assert find_evidence("the field is editable. The column", PAGE) == LINES[3]


def test_a_claim_with_a_quote_in_parts_is_verified():
    chunk = make_chunk(PAGE)
    claim = Claim("Editing needs Data Mapping and role permissions.",
                  "You can only use it if the field is editable. Role permissions apply on top of this.", chunk)
    assert verify_answer(Answer((claim,), 0, 0)) == VerifiedAnswer(
        (VerifiedClaim(claim.text, "\n".join(LINES[3:6]), chunk),), ())


# ---- a quote that starts with a capital where the page has none ---------------------------

def test_a_capital_first_letter_is_accepted_where_the_page_word_is_lowercase():
    # the model started the quote mid-sentence and wrote it like a new sentence
    page = "Daily checks\nBefore each shift, the operator has to log the tank level."
    assert find_evidence("The operator has to log the tank level.", page) == "Before each shift, the operator has to log the tank level."
    assert find_evidence(" The operator", page) == "Before each shift, the operator has to log the tank level."   # leading space, too short for parts


@pytest.mark.parametrize("quote, page", [
    ("MW output", "mW output"),                    # the page word isn't all lowercase: megawatt is not milliwatt
    ("THE pump is serviced", "the pump is serviced"),  # only the first letter may differ
    ("The pump", "the pump\nthe pump"),             # two places
    ("The pump", "The pump\nThe pump\nthe pump"),   # the quote as written is there twice: no lowercase fallback
    ("the pump", "The pump"),                      # only a capital in the quote, not a lowercase one
])
def test_a_changed_first_letter_is_rejected_otherwise(quote, page):
    assert find_evidence(quote, page) is None


def test_a_quote_found_as_written_is_never_looked_up_in_lowercase():
    assert find_evidence("The pump", "the pump starts\nThe pump stops") == "The pump stops"


def test_a_part_of_a_quote_may_also_start_with_a_capital():
    page = "Check the seals monthly.\nRecords show the pump is serviced yearly."
    assert find_evidence("Check the seals monthly. The pump is serviced yearly.", page) == page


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
