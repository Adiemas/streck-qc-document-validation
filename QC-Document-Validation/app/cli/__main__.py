"""streck-qc — developer CLI entry point.

Mirrors docs/07 §3.1. Same surface in Python and C#; pick the runtime
matching your environment.

Run as:
    streck-qc <command> [args...]
    python -m app.cli <command> [args...]
"""
from __future__ import annotations

import click

from app.cli.commands import (
    compare_prompts,
    db,
    extract,
    highlight,
    record,
    replay,
    replay_all,
    rules,
)


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option("0.1.0", prog_name="streck-qc")
def cli() -> None:
    """Streck QC verifier — developer CLI."""


cli.add_command(extract.cmd, name="extract")
cli.add_command(highlight.cmd, name="highlight")
cli.add_command(replay.cmd, name="replay")
cli.add_command(replay_all.cmd, name="replay-all")
cli.add_command(record.cmd, name="record")
cli.add_command(compare_prompts.cmd, name="compare-prompts")
cli.add_command(rules.cmd, name="rules")
cli.add_command(db.cmd, name="db")


if __name__ == "__main__":
    cli()
