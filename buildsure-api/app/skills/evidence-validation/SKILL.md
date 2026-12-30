---
name: evidence-validation
description: Reads each value a second time by another method and compares the two readings.
uses: app.extraction.verify:verify
---

# Evidence validation

Use for every extracted value, before it is stored.

## Input and output
A value and the place it came from. Returns `VERIFIED`, `TEXT_ONLY`, `DISAGREEMENT` or `UNVERIFIED` with an explanation.

## Rules
- The second reading uses another library and the page image. It never reuses the first result.
- A value outside its plausible range is not verified, even when both readings agree.
- A picture that cannot be read leaves the value unverified. It never fails the document.
