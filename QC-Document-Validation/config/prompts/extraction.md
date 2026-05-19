Extract every field defined in the response schema from BOTH documents.

The first document is the Production Order. The second is the Certification of
Compliance.

For each field:
- Extract the value as it appears
- Normalize dates to ISO 8601 in the `value` field
- Preserve the original string in `raw_value_seen`
- Provide a citation with page number and verbatim cited text
- Set a confidence score

Return the structured response. No prose preamble.
