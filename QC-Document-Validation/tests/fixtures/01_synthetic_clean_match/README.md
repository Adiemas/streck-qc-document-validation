# Fixture 01 — Clean Match (synthetic)

## Scenario
All fields match. PO uses US slash dates (e.g. 03/15/2027); COC uses day-mon-year (15-Mar-2027). Both normalize to the same ISO 8601 value — this is the primary use case for the normalization layer.

## Expected behavior
Every field PASSes. Overall PASS.

## Source
Synthesized via scripts/generate_synthetic_fixtures.py.
