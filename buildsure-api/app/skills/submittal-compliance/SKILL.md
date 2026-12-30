---
name: submittal-compliance
description: Compares submitted values with requirements, using versioned rules.
uses: app.rules.engine:evaluate
---

# Submittal compliance

Use when every document of a submittal has been read, and again after a correction or an equipment match.

## Input and output
Requirements, submitted values and the active rules. Returns `PASS`, `FAIL`, `NEEDS_REVIEW` or `NOT_APPLICABLE` with a
reason for each property.

## Rules
- Missing or unverified evidence is `NEEDS_REVIEW`, never `PASS`.
- A schedule copied into a submittal is never used as submitted data.
- Rules without a recorded expert approval cannot give a final result in production.
- No result is an approval. People decide.
