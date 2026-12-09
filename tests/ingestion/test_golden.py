"""Golden test: ingesting the sample PDFs must give exactly the stored output.

The files in tests/golden/ were captured from the code BEFORE the Phase 1 restructure.
A refactor that changes no behaviour must keep this test passing without touching them.
If a later phase changes output on purpose, regenerate them deliberately and review the diff.
"""

from pathlib import Path

from research_assistant.ingestion.ingest import main

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests" / "golden"


def test_sample_pdfs_match_golden_output(tmp_path, capsys):
    out = tmp_path / "data"

    assert main([str(ROOT / "pdfs"), "--out", str(out)]) == 0

    assert (out / "documents.jsonl").read_bytes() == (GOLDEN / "documents.jsonl").read_bytes()
    assert (out / "pages.jsonl").read_bytes() == (GOLDEN / "pages.jsonl").read_bytes()
    report = [line for line in capsys.readouterr().out.splitlines() if not line.startswith("Wrote ")]
    assert report == (GOLDEN / "report.txt").read_text().splitlines()
