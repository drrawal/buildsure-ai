---
name: document-classification
description: Suggests what kind of document a file is, from its first page.
uses: app.documents.classify:suggest
---

# Document classification

Use when a file has been read, before its values are used.

## Input and output
The first page's text and size. Returns a category with the words that led to it, or nothing when the page is not clear.

## Rules
- Two separate signs are needed. One word is never enough.
- The category that a person chose always stays. A different suggestion is shown as something to check.
- Schedules are often printed on drawings, so those two never contradict each other.
