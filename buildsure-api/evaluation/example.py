"""A synthetic package with hand-written labels, to show the format and test the scoring."""

import json
from pathlib import Path

from app.demo import documents as demo

SCHEDULE = [
    ["RTU-1", "5,000", "1.5", "180.0", "135.0", "95", "80/67", "200", "14.6", "460/3/60", "40", "50", "2,200", "R-454B"]
]


def write_example(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "schedule.pdf").write_bytes(demo.schedule(SCHEDULE, "Example", "0"))
    rows = demo.unit_rows(airflow="4,800 CFM @ 1.5 in. w.g.")
    (folder / "product-data.pdf").write_bytes(demo.product_data([("RTU-1", rows)], "Example maker", []))

    def value(prop: str, number: str, unit: str = "", **more: object) -> dict:
        return {"tag": "RTU-1", "property": prop, "value": number, "unit": unit, "page": 1, **more}

    labels = {
        "documents": [
            {
                "file": "schedule.pdf",
                "category": "SCHEDULE",
                "values": [
                    value("AIRFLOW", "5000", "cfm"),
                    value("ESP", "1.5", "in.wg"),
                    value("COOLING_TOTAL", "180", "MBH"),
                    value("EFFICIENCY", "14.6", conditions={"metric": "IEER"}),
                    value("REFRIGERANT", "R-454B"),
                ],
            },
            {
                "file": "product-data.pdf",
                "category": "PRODUCT_DATA",
                "values": [
                    value("AIRFLOW", "4800", "cfm", conditions={"esp": "1.5", "esp_unit": "in.wg"}),
                    value("WEIGHT", "2150", "lb"),
                ],
            },
        ],
        "checks": [
            {"tag": "RTU-1", "property": "AIRFLOW", "status": "FAIL"},
            {"tag": "RTU-1", "property": "COOLING_TOTAL", "status": "PASS"},
            {"tag": "RTU-1", "property": "REFRIGERANT", "status": "PASS"},
        ],
    }
    (folder / "labels.json").write_text(json.dumps(labels, indent=2), encoding="utf-8")
