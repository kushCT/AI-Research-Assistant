"""Ask a question about the ingested PDFs (Features 4 and 5). Each question costs one OpenAI call,
except with --show-prompt, which prints what would be sent and stops.

    python -m research_assistant.answering.ask data/ "How many modules were inspected?"

Connects the steps: load the pages, cut them into chunks, search, let the model answer,
check its quotes. Only claims whose quote was found are shown.
"""

import argparse
import json
import sys
from pathlib import Path

from research_assistant.answering.llm import LlmError
from research_assistant.answering.openai_client import DEFAULT_MODEL, OpenAIClient, build_request, cost_in_dollars
from research_assistant.answering.question_answering import answer_question, build_prompt
from research_assistant.answering.verification import VerifiedAnswer, verify_answer
from research_assistant.retrieval.chunking import chunk_corpus
from research_assistant.retrieval.search import DEFAULT_TOP_K, BM25Index
from research_assistant.storage.corpus import CorpusError, load_corpus


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Answer a question from the ingested PDFs.")
    parser.add_argument("data", type=Path, help="folder with documents.jsonl and pages.jsonl")
    parser.add_argument("question", help="the question, in quotes")
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K, help="most passages to give the model")
    parser.add_argument("--show-prompt", action="store_true",
                        help="print what would be sent to OpenAI, without sending it")
    args = parser.parse_args(argv)
    if args.top_k < 1:
        parser.error("--top-k must be at least 1")   # exits with code 2

    try:
        corpus = load_corpus(args.data)
        hits = BM25Index(chunk_corpus(corpus.pages)).search(args.question, args.top_k)
        if not hits:
            print("No passage in the documents shares a search term with this question.")
            return 0
        chunks = [hit.chunk for hit in hits]
        if args.show_prompt:
            print(_describe_request(build_request(*build_prompt(args.question, chunks))))
            return 0
        answer = answer_question(args.question, chunks, OpenAIClient())
    except (CorpusError, LlmError) as e:
        print(e, file=sys.stderr)
        return 1
    print(_describe(verify_answer(answer)))
    cost = cost_in_dollars(answer.input_tokens, answer.output_tokens)
    print(f"\n{DEFAULT_MODEL}: {answer.input_tokens} input + {answer.output_tokens} output tokens, about ${cost:.5f}")
    return 0


def _describe_request(request: dict) -> str:
    settings = dict(request)   # what is left after taking out the long parts
    instructions, prompt, text = (settings.pop(key) for key in ("instructions", "input", "text"))
    return "\n\n".join([
        "NOT SENT: this is what ask would send to OpenAI.",
        f"=== Instructions ===\n{instructions}",
        f"=== Input ===\n{prompt}",
        f"=== Response schema ===\n{json.dumps(text['format'], indent=2)}",
        f"=== Settings ===\n{json.dumps(settings, indent=2)}",
    ])


def _describe(answer: VerifiedAnswer) -> str:
    if not answer.claims and not answer.rejected:
        # not "not in your documents": search may have missed the right passage
        return "The passages that search found do not answer this question."
    if not answer.claims:   # the model did answer, so this must not look like "no answer"
        return "No answer is shown: the model's quotes could not be confirmed in the cited passages."
    lines = ["Quotes found on the cited pages. Check that they support the statements."]
    for claim in answer.claims:
        evidence = " ".join(claim.evidence.split())   # on one line, for reading
        chunk = claim.chunk
        lines += ["", f"- {claim.text}", f'    "{evidence}"',
                  f"    {chunk.file_name}, page {chunk.page_number} (label {chunk.page_label})"]
    if answer.rejected:   # always said: a removed statement may have been an important exception
        lines += ["", f"Statements removed because their quote could not be confirmed: {len(answer.rejected)}"]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
