"""Synthetic BIM files for the demo workspace and the tests: a BCF file, a Navisworks clash report and an IFC model."""

import io
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape, quoteattr


def bcf(issues: list[dict]) -> bytes:
    """Each issue: guid, title, and optionally status, priority, description, comment, parts."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("bcf.version", '<?xml version="1.0"?><Version VersionId="2.1"/>')
        for i in issues:
            comment = (
                f"<Comment Guid='c-{i['guid']}'><Comment>{escape(i['comment'])}</Comment></Comment>"
                if "comment" in i
                else ""
            )
            archive.writestr(
                f"{i['guid']}/markup.bcf",
                f'<?xml version="1.0" encoding="UTF-8"?><Markup><Topic Guid={quoteattr(i["guid"])} TopicType="Clash" '
                f"TopicStatus={quoteattr(i.get('status', 'Open'))}><Title>{escape(i['title'])}</Title>"
                f"<Priority>{escape(i.get('priority', 'Normal'))}</Priority>"
                f"<Description>{escape(i.get('description', ''))}</Description></Topic>{comment}</Markup>",
            )
            parts = "".join(
                f"<Component IfcGuid={quoteattr(g)}><AuthoringToolId>{escape(n)}</AuthoringToolId></Component>"
                for g, n in i.get("parts", [])
            )
            archive.writestr(
                f"{i['guid']}/viewpoint.bcfv",
                f"<VisualizationInfo><Components><Selection>{parts}</Selection><Visibility DefaultVisibility='true'>"
                "<Exceptions><Component IfcGuid='not-part-of-the-issue'/></Exceptions></Visibility></Components>"
                "<PerspectiveCamera><CameraViewPoint><X>12.5</X><Y>4</Y><Z>3.2</Z></CameraViewPoint></PerspectiveCamera>"
                "</VisualizationInfo>",
            )
    return out.getvalue()


def navisworks(clashes: list[dict], units: str = "ft") -> bytes:
    """Each clash: guid, name, distance, status, grid, parts as (element id, name, layer)."""
    results = ""
    for c in clashes:
        parts = "".join(
            f"<clashobject><objectattribute><name>Element ID</name><value>{escape(e)}</value></objectattribute>"
            f"<layer>{escape(layer)}</layer><pathlink><node>File</node><node>model.nwc</node></pathlink><smarttags><smarttag>"
            f"<name>Item Name</name><value>{escape(n)}</value></smarttag></smarttags></clashobject>"
            for e, n, layer in c["parts"]
        )
        results += (
            f"<clashresult name={quoteattr(c['name'])} guid={quoteattr(c['guid'])} "
            f"status={quoteattr(c['status'])} "
            f'distance="{c["distance"]}"><description>Hard</description><resultstatus>{escape(c["status"].title())}'
            f"</resultstatus><clashpoint>"
            f"<pos3f x='10.5' y='20.25' z='13'/></clashpoint><gridlocation>{escape(c['grid'])}"
            f"</gridlocation><clashobjects>{parts}</clashobjects></clashresult>"
        )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?><exchange units="{units}"><batchtest name="Report"><clashtests>'
        f'<clashtest name="Duct vs Structure" test_type="hard" tolerance="0.01"><clashresults>{results}</clashresults>'
        "</clashtest></clashtests></batchtest></exchange>"
    ).encode()


def ifc(ducts: list[tuple[str, str, float]], terminals: int = 1) -> bytes:
    """Ducts as (name, size, length in feet) and air terminals, on one level."""
    import ifcopenshell
    import ifcopenshell.api.aggregate
    import ifcopenshell.api.group
    import ifcopenshell.api.pset
    import ifcopenshell.api.root
    import ifcopenshell.api.spatial
    import ifcopenshell.api.unit

    model = ifcopenshell.file(schema="IFC4")
    root = ifcopenshell.api.root.create_entity
    project = root(model, ifc_class="IfcProject", name="Synthetic model")
    foot = ifcopenshell.api.unit.add_conversion_based_unit(model, name="foot")
    ifcopenshell.api.unit.assign_unit(model, units=[foot])
    building = root(model, ifc_class="IfcBuilding", name="Building")
    storey = root(model, ifc_class="IfcBuildingStorey", name="Level 3")
    ifcopenshell.api.aggregate.assign_object(model, products=[building], relating_object=project)
    ifcopenshell.api.aggregate.assign_object(model, products=[storey], relating_object=building)
    parts = []
    for name, size, feet in ducts:
        part = root(model, ifc_class="IfcDuctSegment", name=name)
        measure = model.create_entity("IfcLengthMeasure", feet)
        values = ifcopenshell.api.pset.add_pset(model, product=part, name="Dimensions")
        ifcopenshell.api.pset.edit_pset(
            model,
            pset=values,
            properties={"Overall Size": size, "Length": measure},
        )
        parts.append(part)
    parts += [root(model, ifc_class="IfcAirTerminal", name="Supply diffuser") for _ in range(terminals)]
    ifcopenshell.api.spatial.assign_container(model, products=parts, relating_structure=storey)
    system = ifcopenshell.api.group.add_group(model, name="Supply Air 1")
    ifcopenshell.api.group.assign_group(model, products=parts, group=system)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "model.ifc"
        model.write(str(path))
        return path.read_bytes()
