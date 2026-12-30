"""Lists the ducts, pipes, fittings and units of an IFC file.

Run as its own process (python -m app.coordination.ifc FILE): the IFC library is native code, and a damaged file must
not be able to stop the server.
"""

import json
import math
import subprocess
import sys

MAX_ELEMENTS = 100_000
CLASSES = ("IfcDistributionFlowElement", "IfcFlowTerminal")
LENGTHS = ("Length", "NetLength", "GrossLength", "CutLength", "Cut Length")
SIZES = ("Overall Size", "Size", "NominalDiameter", "Nominal Diameter", "Diameter", "Free Size", "FreeSize")
SYSTEMS = ("System Name", "SystemName", "System Type", "System Abbreviation")


def elements(path: str) -> list[dict]:
    import ifcopenshell
    import ifcopenshell.util.element as util
    import ifcopenshell.util.unit as units

    model = ifcopenshell.open(path)
    to_mm = units.calculate_unit_scale(model) * 1000
    rows, seen = [], set()
    for ifc_class in CLASSES:
        for part in model.by_type(ifc_class):
            if part.id() in seen:
                continue
            seen.add(part.id())
            if len(rows) >= MAX_ELEMENTS:
                raise ValueError("too many elements")
            values: dict = {}
            for group in util.get_psets(part).values():
                values.update({k: v for k, v in group.items() if v not in (None, "")})
            kind, place = util.get_type(part), util.get_container(part)
            while place is not None and not place.is_a("IfcBuildingStorey"):
                place = util.get_aggregate(place)
            length = next((values[k] for k in LENGTHS if isinstance(values.get(k), int | float)), None)
            groups = [
                r.RelatingGroup.Name
                for r in getattr(part, "HasAssignments", ()) or ()
                if r.is_a("IfcRelAssignsToGroup")
            ]
            rows.append(
                {
                    "guid": part.GlobalId,
                    "ifc_class": part.is_a(),
                    "name": str(part.Name or "")[:300],
                    "type_name": str(kind.Name or "")[:300] if kind else "",
                    "tag": str(values.get("Mark") or values.get("Tag") or "")[:80],
                    "system": str(
                        next((values[k] for k in SYSTEMS if values.get(k)), "") or next(filter(None, groups), "")
                    )[:200],
                    "level": str(place.Name or "")[:120] if place else "",
                    "size": str(next((values[k] for k in SIZES if values.get(k)), ""))[:80],
                    "length_mm": round(length * to_mm, 1) if length and math.isfinite(length) else None,
                }
            )
    return rows


def read(path: str, timeout: int = 600) -> list[dict]:
    """Raises ValueError when the file cannot be read, whatever the reason."""
    try:
        done = subprocess.run(  # noqa: S603  (our own module; the path is made by us)
            [sys.executable, "-m", "app.coordination.ifc", path], capture_output=True, timeout=timeout, check=True
        )
        return json.loads(done.stdout)
    except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise ValueError("The IFC file could not be read") from exc


if __name__ == "__main__":
    json.dump(elements(sys.argv[1]), sys.stdout)
