---
name: unit-normalization
description: Recognizes units and converts values exactly before they are compared.
uses: app.extraction.units:find_unit, app.extraction.units:to_base
---

# Unit normalization

Use whenever two values are compared.

## Input and output
A decimal number and its printed unit. Returns the value in the base unit of its dimension.

## Rules
- Decimal arithmetic only. The printed value and unit are always kept.
- An unknown unit is not converted.
- A unit that looks wrong, such as 17,424 MBH for a small fan coil, is reported and not silently corrected.
