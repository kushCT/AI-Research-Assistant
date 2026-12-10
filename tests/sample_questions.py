"""Questions about the sample PDFs, shared by the search tests and the tests with the real model."""

# Question -> an exact piece of the page text that answers it.
ANSWERS = {
    # 01: manual
    "What is the inspection record's system capacity?": "System capacity 12.4 kW",
    "What is the system capacity in kW?": "System capacity 12.4 kW",
    "12.4 kW": "System capacity 12.4 kW",
    "SOL-TEST-014": "Site ID SOL-TEST-014",
    "How many modules were inspected?": "Modules inspected 32",
    "What should I do if a panel is damaged?": "If a panel is damaged",
    "Can I work on the roof in the rain?": "Do not begin work during rain",
    # 02: paper
    "What recall did the hybrid method achieve?": "A hybrid method achieved 0.88",
    "recall-at-five score of semantic retrieval": "achieved 0.83",
    "Which score was 0.83?": "achieved 0.83",
    "How is citation completeness defined?": "We also record citation completeness, defined as the",
    "What are the limitations of the collection?": "The collection is small, synthetic",
    # 03: report
    "When should cached answers be invalidated?": "invalidate derived chunks and cached answers",
    "Why keep both physical page numbers and printed labels?": "Physical page numbers support navigation",
    "What is lexical retrieval good for?": "Lexical retrieval is often effective",
    "How should abstention be measured?": "the rate of appropriate abstention",
    "What does the report say about duplicate detection?": "duplicate detection",
    "How should a prototype record source metadata?": "For a prototype, prefer explicit data structures",
    "evaluation": "Evaluation should include questions",
}

# Search finds passages for these, because they share a word, but no passage answers them.
UNANSWERABLE = [
    "What is the battery capacity?",
    "Who manufactured the inverter?",
    "What is the panel's price?",
    "Which recall did the keyword method achieve in 2019?",
    "How many inspectors visited the site?",
]
