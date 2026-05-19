# CLAUDE.md — Developer CLI

Click-based. Two entry points:

```bash
streck-qc <cmd>           # if installed via `pip install -e .`
python -m app.cli <cmd>   # always works
```

## Structure

```
cli/
├── __main__.py            # Click group; registers every command
└── commands/
    ├── extract.py         # streck-qc extract <po> <coc>
    ├── highlight.py       # streck-qc highlight <extraction.json>
    ├── replay.py          # streck-qc replay <raw_response.json>
    ├── replay_all.py      # streck-qc replay-all
    ├── record.py          # streck-qc record <po> <coc> --name <fx>
    ├── compare_prompts.py # streck-qc compare-prompts <a> <b> (stub)
    ├── rules.py           # streck-qc rules {check, show, diff}
    └── db.py              # streck-qc db {status, dump} (stub)
```

## Patterns

- Use Rich (`Console`, `Table`) for output
- Use `[OK]` and `[FAIL]` markers — **NOT** `✓` / `✗`. The Rich
  legacy-Windows renderer chokes on Unicode glyphs in cp1252 console
  (`UnicodeEncodeError`). CliRunner has its own buffer so tests don't
  catch this — verified live on Windows.
- For commands that touch the DB, gate behind explicit args until the
  session factory is wired (P2.F.1–F.4)
- Provide `--from-json` or `--no-api` modes so commands work without an
  API key — critical for tests and demos
- Click commands use `click.exceptions.Exit(code=N)` for non-zero exits
  (NOT `sys.exit` — Click's mechanism is testable via CliRunner)

## Adding a new command

1. New file `cli/commands/<name>.py` exporting a `cmd` (Click command)
2. Register in `cli/__main__.py`:  `cli.add_command(<name>.cmd, name="<name>")`
3. Tests in `tests/unit/test_cli.py` using `click.testing.CliRunner`
4. If it touches the DB or Anthropic, provide a `--from-json` or
   `--dry-run` mode for unit testing

## V1 stubs (full impl in P2.F per ROADMAP)

- **`db status`, `db dump`** — entry points work; need DB session factory
- **`compare-prompts`** — entry point works; needs real fixture PDFs
- **`highlight <job_id>`** — current form requires `--po-pdf` + `--coc-pdf`
  flags; DB-backed form (just job_id) lands when CLI session factory wires

## Working command examples

```bash
# No-API, deterministic
python -m app.cli rules check
python -m app.cli rules show
python -m app.cli replay-all                                    # uses tests/fixtures/
python -m app.cli replay tests/fixtures/01_*/raw_response.json

# Live API (costs tokens)
python -m app.cli extract path/to/po.pdf path/to/coc.pdf
python -m app.cli record path/to/po.pdf path/to/coc.pdf --name 04_my_fixture

# Bypass API with saved JSON
python -m app.cli extract path/to/po.pdf path/to/coc.pdf \
    --from-json my_saved_extraction.json --no-highlight
```
