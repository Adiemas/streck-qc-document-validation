"""Click CliRunner tests for the developer CLI."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from app.cli.__main__ import cli


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


# ============================================================
# `streck-qc` top-level
# ============================================================


def test_cli_top_level_help(runner: CliRunner):
    r = runner.invoke(cli, ["--help"])
    assert r.exit_code == 0
    for sub in ("extract", "highlight", "replay", "replay-all", "record", "rules", "db"):
        assert sub in r.output


# ============================================================
# `streck-qc rules check`
# ============================================================


def test_rules_check_passes_on_shipped_config(runner: CliRunner):
    r = runner.invoke(cli, ["rules", "check"])
    assert r.exit_code == 0, r.output
    assert "✓" in r.output or "valid" in r.output.lower()


def test_rules_check_fails_on_broken_yaml(runner: CliRunner, tmp_path: Path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("rules:\n  - field: foo\n    comparison: nope\n", encoding="utf-8")
    r = runner.invoke(cli, ["rules", "check", "--path", str(bad)])
    assert r.exit_code != 0
    assert "✗" in r.output or "nope" in r.output.lower() or "error" in r.output.lower()


def test_rules_show_lists_each_field(runner: CliRunner):
    r = runner.invoke(cli, ["rules", "show"])
    assert r.exit_code == 0
    # All shipped rule fields should appear in the table
    for f in ("lot_number", "expiration_date", "po_number", "quantity_produced"):
        assert f in r.output


# ============================================================
# `streck-qc replay` and `replay-all`
# ============================================================


def test_replay_runs_against_a_saved_raw_response(runner: CliRunner, tmp_path: Path):
    from tests.unit.builders import build_extraction

    extraction = build_extraction()
    raw_path = tmp_path / "raw.json"
    raw_path.write_text(extraction.model_dump_json(indent=2), encoding="utf-8")
    out = tmp_path / "report.json"

    r = runner.invoke(cli, ["replay", str(raw_path), "--out", str(out)])
    assert r.exit_code == 0, r.output
    body = json.loads(out.read_text(encoding="utf-8"))
    assert body["overall_status"] == "PASS"


def test_replay_exits_nonzero_when_validation_fails(runner: CliRunner, tmp_path: Path):
    from tests.unit.builders import build_extraction

    extraction = build_extraction(coc_overrides={"expiration_date": "2027-03-25"})
    raw_path = tmp_path / "raw.json"
    raw_path.write_text(extraction.model_dump_json(indent=2), encoding="utf-8")
    out = tmp_path / "report.json"

    r = runner.invoke(cli, ["replay", str(raw_path), "--out", str(out)])
    assert r.exit_code != 0
    assert "expiration_date" in r.output


def test_replay_all_exits_zero_with_no_fixtures(runner: CliRunner, tmp_path: Path):
    empty = tmp_path / "empty_fixtures"
    empty.mkdir()
    r = runner.invoke(cli, ["replay-all", "--fixtures-dir", str(empty)])
    assert r.exit_code == 0


# ============================================================
# `streck-qc highlight` + `extract --from-json`
# ============================================================


def test_extract_from_json_runs_without_api(runner: CliRunner, tmp_path: Path):
    """--from-json bypasses the Anthropic API entirely (no token cost)."""
    import io

    import pymupdf

    from tests.unit.builders import build_extraction

    # Synthesize tiny PDFs
    def _pdf(label: str) -> bytes:
        d = pymupdf.open()
        p = d.new_page(width=200, height=200)
        p.insert_text((20, 40), label, fontsize=11)
        buf = io.BytesIO()
        d.save(buf)
        d.close()
        return buf.getvalue()

    po_path = tmp_path / "po.pdf"
    coc_path = tmp_path / "coc.pdf"
    po_path.write_bytes(_pdf("PO"))
    coc_path.write_bytes(_pdf("COC"))

    extraction = build_extraction()
    extraction_json = tmp_path / "extraction.json"
    extraction_json.write_text(extraction.model_dump_json(indent=2), encoding="utf-8")
    out_dir = tmp_path / "out"

    r = runner.invoke(
        cli,
        [
            "extract",
            str(po_path),
            str(coc_path),
            "--out",
            str(out_dir),
            "--from-json",
            str(extraction_json),
            "--no-highlight",  # synthetic PDFs don't contain the cited text
        ],
    )
    assert r.exit_code == 0, r.output
    assert (out_dir / "extraction.json").exists()
    assert (out_dir / "report.json").exists()


# ============================================================
# Stubs
# ============================================================


def test_compare_prompts_stub_is_invocable(runner: CliRunner, tmp_path: Path):
    a = tmp_path / "a.md"
    b = tmp_path / "b.md"
    a.write_text("A")
    b.write_text("B")
    r = runner.invoke(cli, ["compare-prompts", str(a), str(b)])
    assert r.exit_code == 0
    assert "stub" in r.output.lower()


def test_db_status_stub_is_invocable(runner: CliRunner):
    r = runner.invoke(cli, ["db", "status"])
    assert r.exit_code == 0
    assert "stub" in r.output.lower()
