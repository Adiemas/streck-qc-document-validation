"""streck-qc db — database operations.

V1 stub: full implementation queries the live database for job counts +
trace dumps. Hooks in once the session factory is wired into the CLI.
"""
from __future__ import annotations

import click
from rich.console import Console

console = Console()


@click.group()
def cmd() -> None:
    """Database inspection commands."""


@cmd.command("status")
def status() -> None:
    """Show counts of jobs by status."""
    console.print(
        "[yellow]db status is a V1 stub.[/yellow] "
        "Full implementation queries verification_jobs grouped by status. "
        "Lands when the CLI session factory is wired."
    )


@cmd.command("dump")
@click.argument("job_id")
def dump(job_id: str) -> None:
    """Full state dump for a single job (extraction + results + audit)."""
    console.print(
        f"[yellow]db dump is a V1 stub.[/yellow] "
        f"Would dump job {job_id} state (raw_response, field_results, audit_log). "
        f"Lands when the CLI session factory is wired."
    )
