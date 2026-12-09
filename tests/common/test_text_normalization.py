"""normalize_text is a pure function: test it directly. (Moved unchanged from test_pdf_extractor.py.)"""

from research_assistant.common.text_normalization import normalize_text


def test_normalize_expands_ligatures():
    # "ﬁ" (U+FB01) is ONE character; without NFKC, searching "file" wouldn't match it.
    assert normalize_text("ﬁle") == "file"


def test_normalize_collapses_whitespace_and_blank_lines():
    raw = "  Solar\t\tpanels   need \n\n\n\n cleaning.  "
    assert normalize_text(raw) == "Solar panels need\n\ncleaning."


def test_normalize_removes_nul_and_nbsp():
    assert normalize_text("a\x00b c") == "ab c"


def test_normalize_is_deterministic_and_idempotent():
    raw = " ﬁrst \n\n\n line\x00 "
    once = normalize_text(raw)
    assert normalize_text(raw) == once        # same input -> same output
    assert normalize_text(once) == once       # cleaning clean text changes nothing
