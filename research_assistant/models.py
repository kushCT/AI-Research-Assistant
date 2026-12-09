"""Domain models: the shapes of data that flow through the system.

These are plain data containers with no behaviour and no library imports,
so every other module can depend on them without depending on pypdf,
OpenAI, or anything else.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Document:
    """One PDF file.

    doc_id is the SHA-256 hash of the file's bytes: the same content always
    gets the same id (even if renamed), and changed content gets a new one.
    """

    doc_id: str
    file_name: str
    num_pages: int


@dataclass(frozen=True)
class Page:
    """One page of a PDF, the unit a citation points to.

    page_number: physical position in the file, 1-based (1, 2, 3, ...).
    page_label:  the number printed on the page, if the PDF defines one
                 ("iv", "37"). Often differs from page_number in reports
                 and books with front matter.
    text:        normalized extracted text; "" if the page has no text layer
                 (e.g. a scanned image). Empty pages are kept, not dropped,
                 so page numbering stays complete.
    """

    doc_id: str
    file_name: str
    page_number: int
    page_label: str
    text: str


@dataclass(frozen=True)
class Chunk:
    """A piece of one page: the unit that search ranks and the LLM reads.

    Always an exact slice of its page: text == page.text[start:end], where start and end
    are character offsets (Python str indices) into Page.text. Never spans two pages, so a
    citation is always one document and one page. Carries the page's identity fields so it
    can be cited without a lookup.

    chunk_id: f"{doc_id}:{page_number}:{start}-{end}". Deterministic, and identifies the
              exact text (for a given PDF and extractor version).
    """

    chunk_id: str
    doc_id: str
    file_name: str
    page_number: int
    page_label: str
    start: int
    end: int
    text: str
