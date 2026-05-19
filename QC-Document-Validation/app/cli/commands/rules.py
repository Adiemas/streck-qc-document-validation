"""streck-qc rules — validate/inspect config/validation_rules.yaml."""
from __future__ import annotations

import click
from rich.console import Console
from rich.table import Table

from app.services.rule_loader import RuleLoader, RuleValidationError

console = Console()


@click.group()
def cmd() -> None:
    """Validate or inspect the validation rules YAML."""


@cmd.command("check")
@click.option("--path", default="config/validation_rules.yaml", show_default=True)
def check(path: str) -> None:
    """Validate YAML syntax + structure of the rules file."""
    try:
        loader = RuleLoader(path, watch=False)
    except (RuleValidationError, OSError) as exc:
        console.print(f"[red][FAIL][/red] {path}: {exc}")
        raise click.exceptions.Exit(code=1) from None
    n = len(loader.rules)
    console.print(f"[green][OK][/green] {path}: {n} rules valid")


@cmd.command("show")
@click.option("--path", default="config/validation_rules.yaml", show_default=True)
def show(path: str) -> None:
    """Pretty-print the active rules."""
    loader = RuleLoader(path, watch=False)
    table = Table(title=f"Rules — {path}")
    table.add_column("Field", style="cyan")
    table.add_column("Comparison")
    table.add_column("Description")
    for r in loader.rules:
        table.add_row(r["field"], r["comparison"], r.get("description", ""))
    console.print(table)


@cmd.command("diff")
@click.argument("a", type=click.Path(exists=True, dir_okay=False))
@click.argument("b", type=click.Path(exists=True, dir_okay=False))
def diff(a: str, b: str) -> None:
    """Diff two rule files field-by-field."""
    la = RuleLoader(a, watch=False)
    lb = RuleLoader(b, watch=False)
    a_map = {r["field"]: r["comparison"] for r in la.rules}
    b_map = {r["field"]: r["comparison"] for r in lb.rules}
    all_fields = sorted(set(a_map) | set(b_map))
    table = Table(title=f"Diff: {a} vs {b}")
    table.add_column("Field", style="cyan")
    table.add_column(a, style="yellow")
    table.add_column(b, style="green")
    table.add_column("Status")
    for f in all_fields:
        av = a_map.get(f, "—")
        bv = b_map.get(f, "—")
        status = "same" if av == bv else "[red]changed[/red]"
        if av == "—":
            status = "[green]added[/green]"
        elif bv == "—":
            status = "[red]removed[/red]"
        table.add_row(f, av, bv, status)
    console.print(table)
