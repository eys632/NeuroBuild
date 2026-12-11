"""Reviewed unit and type contracts for the sandbox's elementary operations."""
import re


NOTES = (
    (r"world translation|world vertices|world orientation",
     "Keep the pre-existing pose matrix as input. Use translated() for relative offsets and rotated() for angular increments. Each preserves the unedited components. Clockwise is negative. Equal increments apply regardless of initial heading."),
    (r"polygon|vertices|footprint",
     "For world vertices use shape, matrix = s.prism(points, z_min, z_max). This produces both outputs; pass the matrix to product unchanged."),
    (r"group|members|append",
     "Create a Python list. Collect all members in that list before invoking s.group exactly once. IfcGroup has no append, products or members attribute."),
    (r"same all identifiers|unexpected.*root|new rooted entities",
     "Unexpected new identities often indicate unnecessary relationships. Native IFC attributes such as Name, Description and Tag are changed directly on the original object, not with a property set. Only create relationships requested or required for the result."),
    (r"one to one class|position match|world position|world coordinates",
     "Compare world minimum and XYZ size against the requested anchor. If the position is already world XYZ use pose(x,y,z) alone, without multiplying by storey placement. Compare the disk centre rather than the minimum for circular profiles."),
    (r"assigned to requested storey|unique storey",
     "Pass container=s.level(exact_name) explicitly for every applicable product. Z does not select storey membership."),
    (r"free placement has clear world bounds",
     "The proposed envelope intersects another product. Use occupied_max and occupied_min in the measured conflict. Shift the new shape's minimum past an occupied maximum on one horizontal axis with a positive gap; preserve the storey height."),
    (r"through_hole|opening geometry|penetrat|through cut|관통",
     "If a local pose is passed directly to product, it lands at site origin. For EVERY host-relative feature AND its filling use s.world(host) @ pose(local_x,local_y,local_z) including the host rotation. Compute thickness from local limits, allow overrun on both faces. Inspect all failing measurements."),
    (r"\b(?:disk|radius|diameter|circle|circular)\b|직경|지름|원형|원기둥",
     "disk expects RADIUS in metres. Radius = diameter / 2. Recheck diameter against twice the radius. Its XY origin is the centre."),
    (r"\b(?:box|extrude|profile|sweptarea)\b|단면|돌출",
     "box is a complete solid representation. Supply it directly as representation. Never extrude a box or another representation. Only disk/polygon return profiles for extrude."),
    (r"\b(?:matrix|pose|world|translate|placement)\b|이동|배치|회전",
     "Use a 4x4 numpy matrix as the fourth argument of product; pose() returns one. Translation is matrix[:3,3]. Preserve the 3x3 orientation on a translation."),
    (r"\b(?:attributeerror|property|hasproperties|pset|isexternal|propertyset)\b|속성|외벽",
     "IFC entities use case-sensitive attributes Name, GlobalId and ObjectPlacement. Use the typed property API for property sets and Python bools. Do not address an IFC entity as a dict."),
    (r"\b(?:feature|opening|void|fill|filling)\b|개구부",
     "A subtractive feature and its filling are distinct products. Relate them with feature(host,negative) and fill(negative,filling). Ensure real geometric intersection in the same frame."),
    (r"\b(?:assign_container|container|storey|containment)\b|층",
     "The product operation already sets containment and placement. Never set ObjectPlacement to a container or spatial structure."),
    (r"\b(?:gap|aisle|overlap|collision|spacing)\b|간격|통로|충돌",
     "An edge gap equals centre distance minus half of each adjacent extent. Account for the complete footprint, not just reference points."),
)


def guidance(source, report):
    diagnostic = str(report.get("error","")) + " " + " ".join(
        key.replace("_"," ") for key,ok in report.get("checks",{}).items() if not ok)
    ranked = sorted(NOTES, key=lambda entry: bool(re.search(entry[0],diagnostic,re.I)), reverse=True)
    return [note for pattern,note in ranked if re.search(pattern,diagnostic+" "+source,re.I)][:4]
