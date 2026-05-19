"""streck-qc compare-prompts — A/B test two system prompts across fixtures.

V1 stub: the full implementation runs extraction twice per fixture
(swapping the system prompt) and reports field-level deltas. Live API
required, so kept minimal until real fixtures land (file 10 §3.1).
"""
from __future__ import annotations

import click
from rich.console import Console

console = Console()


@click.command()
@click.argument("prompt_a", type=click.Path(exists=True, dir_okay=False))
@click.argument("prompt_b", type=click.Path(exists=True, dir_okay=False))
@click.option(
    "--fixtures",
    default="tests/fixtures",
    show_default=True,
    type=click.Path(file_okay=False),
)
def cmd(prompt_a: str, prompt_b: str, fixtures: str) -> None:
    """A/B compare two system prompts across the fixture set."""
    console.print(
        "[yellow]compare-prompts is a V1 stub.[/yellow] "
        "Full implementation runs extraction twice per fixture (swapping the "
        "system prompt) and reports field-level deltas. Land once real PO/COC "
        "fixtures are available (see docs/10 §3.1)."
    )
    console.print(f"Would compare:\n  A = {prompt_a}\n  B = {prompt_b}\n  over fixtures in {fixtures}")
