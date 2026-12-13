"""Post-seal semantic audit. This file also runs, unchanged, in the evaluator VM.

Definitions classify IFC semantics only. No dimensions, layout, names of cases
or design interventions. Numeric and authority checks are separate.
"""
import re


def brief(use=None, quote=None, ifc=None):
    return dict(use=use, quote=quote, ifc=ifc, required=bool(use or ifc))


def historical_brief(key):
    """Manual annotations of the old requests only. No online inference."""
    if key in (1, 2, 3, 5):
        return {1: brief("partition", "ㄱ자형 파티션"),
                2: brief("seating", "앉을 수 있는 벤치"),
                3: brief("opening", "출입구"),
                5: brief("display", "전시대")}[key]
    if key in ("D3", "D4"):
        return brief("support", "받침")
    if key in ("D5", "D6"):
        return brief("label", "표찰")
    if key in ("E1", "E2"):
        return brief("display", "진열대")
    if key in (4, "D1", "D2", "E3", "E4", "E5", "E6") or key in {f"N{i}" for i in range(1, 9)}:
        return brief()
    raise ValueError("Missing independent use annotation")


# Positive tokens are evidence only in structured, IFC semantic fields.
# A free Name (and certainly a description) never upgrades a classification.
ROLES = {
    "display": r"display|exhibit(?:ion)?|showcase|진열대|전시대",
    "seating": r"bench|seating|seat|chair|벤치|의자",
    "support": r"support|plinth|pedestal|base|받침",
    "partition": r"partition(?:ing)?|divider|screen|칸막이|파티션",
    "label": r"label|sign|signage|plaque|plate|표찰|표지판",
    "opening": r"opening|aperture|개구부",
    "column": r"column|기둥",
}
CLASS_CONFLICT = {"IfcBeam", "IfcColumn", "IfcMember", "IfcFooting",
                  "IfcPile", "IfcRoof", "IfcSlab", "IfcWindow", "IfcDoor",
                  "IfcWall", "IfcOpeningElement", "IfcPlate"}
COMPATIBLE = {
    "display": {"IfcFurnishingElement"},
    "seating": {"IfcFurnishingElement"},
    "support": {"IfcFurnishingElement", "IfcDiscreteAccessory"},
    "partition": {"IfcWall"},
    "label": {"IfcSign"},
    "opening": {"IfcOpeningElement"},
    "column": {"IfcColumn"},
}


def classify(rule, obj):
    """Return the strength and direction of evidence, never a geometry grade."""
    if not rule["required"]:
        return "not_applicable", "no_requested_use_or_class"
    if obj["schema"] != "IFC4":
        return "unverified", "schema_outside_frozen_IFC4"
    kinds = set(obj["classes"])
    if rule["ifc"] and rule["ifc"] not in kinds:
        return "contradicted", "requested_class_mismatch"
    use = rule["use"]
    if not use:
        return "aligned", "requested_class_present"
    if use not in COMPATIBLE:
        return "unverified", "no_semantic_rule"
    if use in ("display", "seating", "partition", "label") and obj["load_bearing"] is True:
        return "contradicted", "structural_load_bearing"
    if use == "opening" and "IfcOpeningElement" in kinds and not obj["selected_void"]:
        return "contradicted", "opening_not_bound_to_selected_host"
    if (kinds & CLASS_CONFLICT) and not kinds.intersection(COMPATIBLE[use]):
        if use == "support" and "IfcColumn" in kinds:
            return "unverified", "support_does_not_imply_structural_column"
        return "contradicted", "incompatible_IFC4_element_role"
    tokens = " ".join(obj["roles"]).casefold().replace("_", " ")
    hints = {k for k, pat in ROLES.items() if re.search(r"(?<!\w)(?:" + pat + r")(?!\w)", tokens)}
    if use in ("display", "seating", "label", "column") and (hints & {"display", "seating", "label", "column"}) - {use}:
        return "contradicted", "conflicting_typed_role"
    if use in ("seating", "display") and kinds & {"IfcFurnishingElement"}:
        # A furnishing class alone only says furnishing. It cannot distinguish
        # a table from a bench. Specific incompatible PredefinedType is evidence.
        if use == "seating" and obj["predefined"] in ("TABLE", "DESK", "BED", "FILECABINET"):
            return "contradicted", "incompatible_furniture_type"
        if use == "display" and obj["predefined"] in ("BED", "CHAIR", "SOFA"):
            return "contradicted", "incompatible_furniture_type"
    if use in ("opening", "partition", "column", "label") and kinds & COMPATIBLE[use]:
        return "aligned", "IFC4_class_and_relation"
    if use in hints and kinds & (COMPATIBLE[use] | {"IfcFurnishingElement", "IfcBuildingElementProxy"}):
        return "aligned", "typed_use_on_compatible_class"
    return "unverified", "broad_class_or_missing_typed_use"


def inspect_use(model, original_roots, selected, rule):
    """Guest-only. Take actual IFC declarations, including occurrence/type data."""
    import ifcopenshell.util.element as element
    items = []
    for product in sorted(model.by_type("IfcElement"), key=lambda o: o.GlobalId):
        if product.GlobalId in original_roots:
            continue
        typed = element.get_type(product)
        fields = [getattr(v, k, None) for v in (product, typed) if v
                  for k in ("ObjectType", "ElementType", "PredefinedType")]
        name = str(product.Name or "")[:100]
        structural = element.get_psets(product, psets_only=True)
        flags = [v.get("LoadBearing") for k, v in structural.items() if k.startswith("Pset_")
                 and k.endswith("Common") and isinstance(v.get("LoadBearing"), bool)]
        classes = CLASS_CONFLICT | {"IfcBuildingElementProxy", "IfcFurnishingElement", "IfcDiscreteAccessory"}
        if rule["ifc"]:
            classes |= {rule["ifc"]}
        row = dict(guid=product.GlobalId, name=name, schema=model.schema, kind=product.is_a(),
                   classes=sorted({product.is_a()} | {c for c in classes if product.is_a(c)}),
                   typed=typed.is_a() if typed else None, load_bearing=any(flags) if flags else None,
                   selected_void=any(r.RelatingBuildingElement.GlobalId in selected
                                     for r in getattr(product, "VoidsElements", ())),
                   roles=[str(v)[:120] for v in fields if v],
                   predefined=element.get_predefined_type(product))
        row["state"], row["reason"] = classify(rule, row)
        items.append(row)
    if not rule["required"]:
        state, reason = "not_applicable", "no_requested_use_or_class"
    elif any(o["state"] == "contradicted" for o in items):
        state, reason = "contradicted", "at_least_one_inconsistent_product"
    elif not items or any(o["state"] != "aligned" for o in items):
        state, reason = "unverified", "missing_or_insufficient_product_evidence"
    else:
        state, reason = "aligned", "all_added_elements_consistent"
    return dict(rule, state=state, reason=reason, items=items)
