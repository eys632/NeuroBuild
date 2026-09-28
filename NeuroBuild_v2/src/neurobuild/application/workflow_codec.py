"""Versioned JSON snapshots; no pickle, executable names, or model-supplied IDs."""

from dataclasses import fields, is_dataclass
from decimal import Decimal
from enum import Enum
from uuid import UUID

from neurobuild.domain.contracts import (
    Length, LengthUnit, MoveFurniture, Proposal, ProposalApproval, RequirementStatus,
    SemanticRequirement, Target, TargetConfirmation,
)
from neurobuild.infrastructure.ifc_engine import InventoryItem
from .workflow import Workflow, WorkflowStatus


def data(value):
    if is_dataclass(value):
        return {field.name: data(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, (UUID, Decimal, Enum)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [data(item) for item in value]
    if isinstance(value, dict):
        return {key: data(item) for key, item in value.items()}
    return value


def _operation(value):
    if value is None:
        return None
    result = dict(value)
    for axis in ("dx", "dy"):
        result[axis] = Length(Decimal(value[axis]["value"]), LengthUnit(value[axis]["unit"]))
    return MoveFurniture(**result)


def _ids(value):
    return {key: UUID(item) if key.endswith("_id") and item is not None else item
            for key, item in value.items()}


def workflow_from_data(value):
    req = _ids(value["requirement"])
    req.update(status=RequirementStatus(req["status"]), operation=_operation(req["operation"]))
    result = _ids(value)
    result.update(requirement=SemanticRequirement(**req), status=WorkflowStatus(value["status"]),
                  inventory=tuple(InventoryItem(Target(**item["target"]), item["name"])
                                  for item in value["inventory"]))
    for key, kind in (("confirmation", TargetConfirmation), ("proposal", Proposal),
                      ("approval", ProposalApproval)):
        if value[key] is not None:
            item = _ids(value[key])
            if "target" in item:
                item["target"] = Target(**item["target"])
            if "operation" in item:
                item["operation"] = _operation(item["operation"])
            result[key] = kind(**item)
    return Workflow(**result)
