"""One error type for "this file could not be ingested", carrying a reason.

Library-specific exceptions (pypdf's) are translated into PdfExtractionError at the
library boundary (pypdf_backend.py), so no other module depends on the library's errors.

The reasons differ only in data, not in behaviour, so they are values of one enum
rather than separate exception subclasses. Only reasons the code can actually produce
are listed; Phase 3 adds UNSUPPORTED, MISSING_DEPENDENCY and NO_PAGES.
"""

from enum import Enum


class FailureReason(Enum):
    UNREADABLE_FILE = "cannot read file"
    NOT_A_PDF = "not a readable PDF"
    PASSWORD = "encrypted with a password"


def describe_failure(file_name: str, reason: FailureReason, detail: str = "") -> str:
    """The one-line message shown in the report, e.g. 'notes.pdf: not a readable PDF (EOF)'."""
    message = f"{file_name}: {reason.value}"
    return f"{message} ({detail})" if detail else message


class PdfExtractionError(Exception):
    """A PDF could not be ingested. `reason` says why; `detail` is the underlying message."""

    def __init__(self, reason: FailureReason, file_name: str, detail: str = "") -> None:
        super().__init__(describe_failure(file_name, reason, detail))
        self.reason = reason
        self.file_name = file_name
        self.detail = detail
