"""Deterministic text cleanup, shared by every feature that compares text.

Lives in its own module so search (Feature 3) and quote verification (Feature 5) can
normalize queries and quotes with the exact same function, without importing PDF code.
"""

import re
import unicodedata


def normalize_text(text: str) -> str:
    """Deterministic cleanup of extracted text. Same input -> same output, always.

    - NFKC Unicode normalization: turns compatibility characters into plain ones,
      e.g. the ligature "ﬁ" -> "fi", full-width "Ａ" -> "A", non-breaking space -> space.
    - Removes NUL characters some PDFs emit.
    - Collapses runs of spaces/tabs, trims spaces at line ends,
      and limits blank lines to one.
    """
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\x00", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
