# Measuring accuracy

This runs the real document reader and rules on packages whose correct answers are known, and compares the result with the
targets in blueprint v2. It uses a temporary database, so nothing reaches the application.

```sh
python -m app.cli evaluate C:/packages --example   # writes a small synthetic package first
python -m app.cli evaluate C:/packages
```

## One folder per package

Put the PDFs and a `labels.json` in it. Keep real packages outside this repository.

```json
{
  "documents": [
    {
      "file": "schedule.pdf",
      "category": "SCHEDULE",
      "scanned": false,
      "values": [
        { "tag": "RTU-1", "property": "AIRFLOW", "value": "5000", "unit": "cfm", "page": 1,
          "box": [340.7, 145.9, 363.2, 154.9] }
      ]
    }
  ],
  "checks": [{ "tag": "RTU-1", "property": "AIRFLOW", "status": "FAIL" }]
}
```

- `category`: `SCHEDULE`, `SPECIFICATION`, `PRODUCT_DATA` or `DRAWING`.
- `property`: a key from `app/extraction/properties.py`; `unit`: a key from `app/extraction/units.py`.
- `box` (optional): left, top, right and bottom in PDF points from the top left of the page, before rotation.
- `conditions` (optional): such as `{"metric": "IEER"}`, `{"basis": "OUTPUT"}` or `{"esp": "1.5", "esp_unit": "in.wg"}`.

## Rules for a fair result

- A domain expert writes the labels from the PDF, **not** from this tool's output. A second person checks them.
- Label every value a rule uses, including the hard ones.
- Keep the gate packages away from the developers, and measure them once.
- A missing value counts as wrong and not flagged.
