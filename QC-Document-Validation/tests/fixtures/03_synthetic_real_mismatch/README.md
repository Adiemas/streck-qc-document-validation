# Fixture 03 — Real Mismatch (synthetic)

## Scenario
The COC's expiration date is off by 10 days (typo: 25 instead of 15). All other fields agree. This is the exact class of error this app is built to catch.

## Expected behavior
expiration_date FAILs. All other fields PASS. Overall FAIL.

## Source
Synthesized via scripts/generate_synthetic_fixtures.py.
