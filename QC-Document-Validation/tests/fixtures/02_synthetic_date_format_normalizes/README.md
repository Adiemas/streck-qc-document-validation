# Fixture 02 — Date Format Normalizes to Match (synthetic)

## Scenario
PO uses MM/DD/YYYY; COC uses 'Month DD, YYYY'. COC also adds a '-A' suffix to the PO number reference — prefix-rule should still PASS that field.

## Expected behavior
All fields PASS after normalization. Overall PASS.

## Source
Synthesized via scripts/generate_synthetic_fixtures.py.
