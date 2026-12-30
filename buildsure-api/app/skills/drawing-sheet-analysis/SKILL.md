---
name: drawing-sheet-analysis
description: Reads equipment schedules on drawings, and finds what changed between two sheets.
uses: app.extraction.parsers:parse_tables, app.revisions.drawing:compare_pages
---

# Drawing sheet analysis

Use for drawings and schedules, and when two revisions are compared.

## Input and output
Reading: one page; returns the values in its equipment schedules. Comparing: the same sheet in two revisions; returns
changed text, and changed lines and symbols, each with its position.

## Rules
- Loose numbers on a drawing are dimensions and notes. Requirements come from its schedules only.
- Two numbers in one cell are never guessed apart. The value goes to a person.
- Two numbers that swapped places are two changes, never "moved".
- Sheets with more than 60,000 shapes are read as text only, and the document says so.
