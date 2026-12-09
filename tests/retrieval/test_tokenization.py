"""tokenize is a pure function: text in, search terms out."""

import pytest

from research_assistant.common.text_normalization import normalize_text
from research_assistant.retrieval.tokenization import STOPWORDS, tokenize


# ---- words and stopwords -----------------------------------------------------------------

def test_lowercases_splits_on_punctuation_and_drops_stopwords():
    assert tokenize("What is the Inverter status?") == ["inverter", "status"]


def test_keeps_order_and_repeats():
    # BM25 counts how often a term occurs, so repeats must survive.
    assert tokenize("Panel, cable, panel") == ["panel", "cable", "panel"]


# ---- contractions and negation -----------------------------------------------------------

@pytest.mark.parametrize("contraction, expanded", [
    ("don't", "do not"),
    ("can't", "can not"),
    ("cannot", "can not"),
    ("won't", "will not"),
    ("shan't", "shall not"),
    ("shouldn't", "should not"),
    ("doesn't", "does not"),
    ("isn't", "is not"),
    ("mustn't", "must not"),
    ("you're", "you are"),
    ("we've", "we have"),
    ("they'll", "they will"),
    ("I'm", "I am"),
])
def test_contraction_gives_the_same_terms_as_its_long_form(contraction, expanded):
    assert tokenize(contraction) == tokenize(expanded)


@pytest.mark.parametrize("text, terms", [
    ("Do not reset the inverter", ["not", "reset", "inverter"]),
    ("Don't reset the inverter", ["not", "reset", "inverter"]),
    ("DON'T reset the inverter", ["not", "reset", "inverter"]),
    ("You can't reset the inverter", ["you", "not", "reset", "inverter"]),
    ("It won't reset", ["will", "not", "reset"]),
    ("Never reset without approval", ["never", "reset", "without", "approval"]),
    ("No visible damage", ["no", "visible", "damage"]),
])
def test_negation_survives(text, terms):
    assert tokenize(text) == terms


def test_negation_words_are_not_stopwords():
    # Guards against someone later pasting in a standard stopword list, which has these.
    assert STOPWORDS.isdisjoint({"not", "no", "nor", "never", "none", "without"})


# ---- possessives -------------------------------------------------------------------------

@pytest.mark.parametrize("text, terms", [
    ("manual's", ["manual"]),
    ("the system's capacity", ["system", "capacity"]),
    ("technicians' tools", ["technicians", "tools"]),
])
def test_possessive_ending_is_removed(text, terms):
    assert tokenize(text) == terms


# ---- numbers, units, identifiers ---------------------------------------------------------

@pytest.mark.parametrize("text, terms", [
    ("12.4", ["12.4"]),
    ("1,000 modules", ["1,000", "modules"]),
    ("See section 3.", ["see", "section", "3"]),   # a sentence's full stop is not a decimal
])
def test_numbers_stay_whole(text, terms):
    assert tokenize(text) == terms


@pytest.mark.parametrize("text, terms", [
    ("2.5kW", ["2.5", "kw"]),
    ("2.5 kW", ["2.5", "kw"]),
    ("25kW", ["25", "kw"]),
    ("25 kW", ["25", "kw"]),
])
def test_value_and_unit_split_the_same_with_or_without_a_space(text, terms):
    assert tokenize(text) == terms


@pytest.mark.parametrize("text, terms", [
    ("SOL-TEST-014", ["sol", "test", "014"]),   # leading zero kept: "014" is not 14
    ("Q2 2025", ["q2", "2025"]),                # a digit after a letter stays attached
    ("page_label", ["page", "label"]),
])
def test_identifiers(text, terms):
    assert tokenize(text) == terms


@pytest.mark.parametrize("text, terms", [
    ("Model S", ["model", "s"]),
    ("T-5", ["t", "5"]),
    ("manual's", ["manual"]),   # no stray "s"
    ("don't", ["not"]),         # no stray "t"
])
def test_s_and_t_are_kept_in_identifiers_but_not_left_over_from_apostrophes(text, terms):
    # "s" and "t" were once stopwords, to hide such leftovers; that also broke identifiers.
    assert tokenize(text) == terms


# ---- nothing to search for ---------------------------------------------------------------

@pytest.mark.parametrize("text", ["", "  \n\t ", "???", "— … '' ’", "How is it?"])
def test_text_without_search_terms_gives_an_empty_list(text):
    assert tokenize(text) == []


# ---- questions and documents must agree --------------------------------------------------

@pytest.mark.parametrize("question, document", [
    ("don't reset", "don’t reset"),                  # typed ' vs the PDF's typographic ’
    ("the system's capacity", "The system’s\ncapacity"),
    ("file size", "ﬁle size"),                       # ligature
    ("recall at five", "Recall-at-five"),
    ("12.4 kw", "12.4 kW"),                     # non-breaking space
])
def test_typed_question_matches_typeset_document(question, document):
    assert tokenize(question) == tokenize(document)


def test_normalizing_first_changes_nothing():
    # Page text was normalized at ingest; a question was not. Both must give the same terms.
    raw = "  The ﬁeld\x00 manual’s  2.5 kW limit:\n\n\n don’t exceed it. "
    assert tokenize(raw) == tokenize(normalize_text(raw))
    assert tokenize(raw) == ["field", "manual", "2.5", "kw", "limit", "not", "exceed"]
