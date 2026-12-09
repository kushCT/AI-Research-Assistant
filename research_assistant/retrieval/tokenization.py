"""Turn text into search terms (Feature 3).

Chunks and questions must go through this same function: keyword search only matches terms
that are exactly equal. The terms are for matching only; they are never shown or quoted, so
changing words here ("don't" -> "do not") does not affect citations or Page.text.
"""

import re

from research_assistant.common.text_normalization import normalize_text

# Words too common to say what a text is about. English only. Negations ("not", "no",
# "never", "without") are deliberately absent: they carry the meaning of safety instructions.
STOPWORDS = frozenset("""
    a an the and or
    at by for from in of on to with
    are be is was were can did do does should
    how what when where which who why
    i it its that this
""".split())

# NFKC leaves these alone, but PDFs use them as apostrophes: ’ ‘ ʼ
_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'"})

# Applied in order, to lowercase text. The irregular forms must come before the general
# "n't" rule, which would turn "can't" into "ca not".
_EXPANSIONS = [
    (re.compile(r"\bcan't\b|\bcannot\b"), "can not"),
    (re.compile(r"\bwon't\b"), "will not"),
    (re.compile(r"\bshan't\b"), "shall not"),
    (re.compile(r"n't\b"), " not"),
    (re.compile(r"(?<=\w)'re\b"), " are"),
    (re.compile(r"(?<=\w)'ve\b"), " have"),
    (re.compile(r"(?<=\w)'ll\b"), " will"),
    (re.compile(r"(?<=\w)'m\b"), " am"),
    (re.compile(r"(?<=\w)'s\b"), ""),   # possessive, or "it's": "is" is a stopword anyway
]

# A number, with its decimal or thousands separators ("12.4", "1,000"), or a word starting
# with a letter ("q2"). A number ends where letters begin, so "25kw" gives "25", "kw".
_TERM = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_][^\W_]*")


def tokenize(text: str) -> list[str]:
    """Search terms of a text, in order, repeats kept. [] if it has none ("How is it?")."""
    text = normalize_text(text).translate(_APOSTROPHES).lower()
    for pattern, replacement in _EXPANSIONS:
        text = pattern.sub(replacement, text)
    return [term for term in _TERM.findall(text) if term not in STOPWORDS]
