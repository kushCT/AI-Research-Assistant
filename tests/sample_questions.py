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

# The same, but asked in other words than the PDFs use, as a user would.
REWORDED = {
    "When did the inspection take place?": "Inspection date 14 April 2026",
    "Is it safe to climb up when it is raining?": "Do not begin work during rain",
    "What do I do with a broken panel?": "If a panel is damaged",
    "Was any broken glass seen?": "no visible glass damage",
    "Which approach had the best recall?": "A hybrid method achieved 0.88",
    "How well did keyword search perform?": "recall-at-five score of 0.71",
    "Does the paper admit any weaknesses?": "The collection is small, synthetic",
    "What happens to old answers when a PDF is updated?": "invalidate derived chunks and cached answers",
    "Why do we need two kinds of page numbers?": "Physical page numbers support navigation",
    "When is keyword matching a good choice?": "Lexical retrieval is often effective",
}

# Keyword search misses the answer to these: no word in common with it (Feature 8).
MISSED_BY_SEARCH = {
    "How big is the solar installation?": "System capacity 12.4 kW",
    "How many panels did the inspector check?": "Modules inspected 32",
}

# Search finds passages for these, because they share a word, but no passage answers them.
UNANSWERABLE = [
    "What is the battery capacity?",
    "Who manufactured the inverter?",
    "What is the panel's price?",
    "Which recall did the keyword method achieve in 2019?",
    "How many inspectors visited the site?",
    "What voltage does the inverter produce?",
    "Who wrote the inspection report?",
    "How long did the inspection take?",
    "What is the recall of the reranking method?",
    "What was the system capacity in 2019?",
    "How many modules were replaced?",   # the PDF says how many were inspected
    "What does the annual inspection cost?",
]
