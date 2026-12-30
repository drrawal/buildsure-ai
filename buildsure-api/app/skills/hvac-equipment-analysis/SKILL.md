---
name: hvac-equipment-analysis
description: Finds equipment tags and links each value to its unit.
uses: app.extraction.parsers:parse_lines, app.extraction.properties:normalize_tag
---

# HVAC equipment analysis

Use for product data, drawings and schedules.

## Input and output
One page and the unit named on the page before. Returns values with their unit, property and conditions.

## Rules
- A value belongs to a unit only when the page or line names that unit.
- A page that names several units is linked to none of them.
- Heating input and output, and airflow with and without static pressure, stay separate.
