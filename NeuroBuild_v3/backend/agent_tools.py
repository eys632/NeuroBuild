"""Revision-scoped data and API tools for the experimental BIM agent."""

from collections.abc import Sequence
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import sandbox_runner
from .agent_api_knowledge import ENTRIES, documentation, module_for


class ToolError(ValueError):
    """A tool invocation could not provide a verified answer."""


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


GUID = Annotated[str, Field(pattern=r"^[0-3][0-9A-Za-z_$]{21}$", max_length=22)]
ClassName = Annotated[str, Field(pattern=r"^Ifc[A-Za-z0-9]{1,100}$")]
Label = Annotated[str, Field(max_length=120)]
Vector = Annotated[list[float], Field(min_length=2, max_length=3)]
Count = Annotated[int, Field(ge=0)]


class Query(Contract):
    ifc_class: ClassName = "IfcProduct"
    name_contains: Label = ""
    offset: Annotated[int, Field(ge=0, le=200000)] = 0
    limit: Annotated[int, Field(ge=1, le=20)] = 8


class Inspect(Contract):
    global_id: GUID


class Search(Contract):
    query: Annotated[str, Field(min_length=1, max_length=240)]
    limit: Annotated[int, Field(ge=1, le=8)] = 4


class Example(Contract):
    api: Annotated[str, Field(min_length=1, max_length=120)]


class Ref(Contract):
    global_id: GUID
    ifc_class: ClassName
    name: Label | None


class Unit(Contract):
    kind: Label | None
    type: ClassName
    name: Label | None
    prefix: Label | None


class Context(Contract):
    type: Label | None
    origin_project_units: Vector | None
    z_axis: Vector | None
    x_axis: Vector | None
    true_north: Vector | None


class CoordinateOperation(Contract):
    type: ClassName
    target_crs: Label | None
    Eastings: float | None
    Northings: float | None
    OrthogonalHeight: float | None
    XAxisAbscissa: float | None
    XAxisOrdinate: float | None
    Scale: float | None


class Storey(Ref):
    elevation_m: float | None


class Summary(Contract):
    ifc_schema: Label = Field(alias="schema")
    project: Ref
    length_unit_to_m: Annotated[float, Field(gt=0)]
    units: list[Unit] = Field(max_length=24)
    coordinate_contexts: list[Context] = Field(max_length=8)
    coordinate_operations: list[CoordinateOperation] = Field(max_length=8)
    storey_count: Count
    storeys: list[Storey] = Field(max_length=16)
    product_counts: dict[ClassName, Count] = Field(max_length=64)
    selected: list[Ref] = Field(max_length=16)


class Evidence(Contract):
    wall: bool | None = Field(default=None, alias="Pset_WallCommon.IsExternal")
    boundaries: list[Label] | None = Field(default=None, alias="IfcRelSpaceBoundary.InternalOrExternalBoundary", max_length=8)


class Row(Ref):
    external_evidence: Evidence | None = None


class Page(Contract):
    total: Count
    objects: list[Row] = Field(max_length=20)
    class_exists: bool
    next_offset: Count | None


class Relationship(Contract):
    relation: ClassName
    relation_id: GUID
    other: Ref


class Bounds(Contract):
    min: Vector
    max: Vector
    size: Vector


MatrixRow = Annotated[list[float], Field(min_length=4, max_length=4)]


class Details(Row):
    predefined_type: Label | None
    relationships: list[Relationship] = Field(max_length=24)
    relationship_count: Count
    derived_world_matrix_m: Annotated[list[MatrixRow], Field(min_length=4, max_length=4)] | None
    derived_bounds_m: Bounds | None
    mesh_status: Literal["no_representation", "computed", "unavailable"]


class ObjectResult(Contract):
    found: bool
    object: Details | None


class Knowledge(Contract):
    versions: dict[Label, Label] = Field(max_length=4)
    signatures: dict[Label, Annotated[str, Field(max_length=1000)]] = Field(max_length=100)


_ARGUMENTS = {"inspect_model": Contract, "query_objects": Query, "inspect_object": Inspect,
              "lookup_api": Search, "read_example": Example}
TOOL_SCHEMAS = {name: model.model_json_schema() for name, model in _ARGUMENTS.items()}
_RESULTS = {"inspect_model": Summary, "query_objects": Page, "inspect_object": ObjectResult,
            "api_knowledge": Knowledge}
_PROBE = Path(__file__).with_name("agent_guest_inspect.py")
_ENTRIES = {entry.name: entry for entry in ENTRIES}
_EXPECTED = {"ifcopenshell": "0.8.4", "numpy": "2.2.6", "shapely": "2.1.2"}


def knowledge_digest() -> str:
    digest = sha256()
    for path in (Path(__file__), _PROBE, _PROBE.with_name("agent_api_knowledge.py")):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _rank(query):
    terms = {term.lower() for term in re.findall(r"[\w]+", query, flags=re.UNICODE)}
    if not terms:
        return []
    ranked = []
    for entry in ENTRIES:
        name = entry.name.lower()
        leaf = name.split(".")[-1]
        words = set(re.findall(r"[^\W_]+", (leaf + " " + entry.keywords).lower()))
        score = sum(4 for word in terms if word in words)
        score += 12 * (leaf in terms) + 30 * (name == query.strip().casefold())
        if score:
            ranked.append((score, entry))
    return [entry for _, entry in sorted(ranked, key=lambda item: -item[0])]


class AgentTools:
    def __init__(self, input_ifc: bytes, revision: str, selected_ids: Sequence[str] = ()):
        if type(input_ifc) is not bytes or not 0 < len(input_ifc) <= sandbox_runner.MAX_IFC:
            raise ToolError("A bounded immutable IFC revision is required.")
        if not isinstance(revision, str) or not 0 < len(revision) <= 160:
            raise ToolError("Invalid revision identity.")
        if not isinstance(selected_ids, (tuple, list)) or len(selected_ids) > 16:
            raise ToolError("At most 16 selected GlobalIds are supported.")
        try:
            self.selected = tuple(Inspect(global_id=guid).global_id for guid in selected_ids)
        except ValidationError as exc:
            raise ToolError("A selected GlobalId is malformed.") from exc
        self._input = input_ifc
        self.revision = revision
        self.input_sha256 = sha256(input_ifc).hexdigest()
        self._knowledge = None
        self._cache = {}

    def _probe(self, name, args):
        spec = {"name": name, "arguments": args, "input_sha256": self.input_sha256}
        # repr serializes only validated primitive literals. No model text becomes Python syntax.
        source = _PROBE.read_text(encoding="utf-8") + "\nexecute(" + repr(spec) + ")\n"
        run = sandbox_runner.run_code(source, self._input)
        job_id = run["job_id"]
        if run["status"] != "succeeded" or run["verification"]["status"] != "passed":
            detail = (run.get("error") or run["verification"].get("detail") or run["status"])[:360]
            raise ToolError(f"Guest {name} failed ({job_id}): {detail}")
        candidate = sandbox_runner.read_artifact(job_id, "candidate.ifc")
        if sha256(candidate).hexdigest() != self.input_sha256:
            raise ToolError(f"Guest inspection changed the input bytes ({job_id}).")
        try:
            reply = json.loads(run["stdout"])
            if (not isinstance(reply, dict) or set(reply) != {"name", "input_sha256", "data"}
                    or reply["name"] != name or reply["input_sha256"] != self.input_sha256):
                raise ValueError("Mismatched probe envelope")
            clean = _RESULTS[name].model_validate(reply["data"])
        except (ValidationError, ValueError, RecursionError) as exc:
            raise ToolError(f"Guest {name} returned invalid output ({job_id}).") from exc
        return clean.model_dump(by_alias=True, exclude_unset=True), job_id

    def _load_knowledge(self):
        if self._knowledge is None:
            entries = [(e.name, module_for(e.name), e.example) for e in ENTRIES]
            data, job_id = self._probe("api_knowledge", {"entries": entries})
            versions = data["versions"]
            if (not versions.get("python", "").startswith("3.12.") or
                    any(versions.get(k) != v for k, v in _EXPECTED.items()) or
                    set(data["signatures"]) != _ENTRIES.keys()):
                raise ToolError(f"The live guest API catalogue differs from its pinned environment ({job_id}).")
            self._knowledge = data, job_id
        return self._knowledge

    def call(self, name: str, arguments: dict) -> dict:
        if type(name) is not str or name not in _ARGUMENTS or type(arguments) is not dict:
            raise ToolError("Unknown query tool or invalid arguments object.")
        try:
            args = _ARGUMENTS[name].model_validate(arguments).model_dump()
        except ValidationError as exc:
            raise ToolError(f"Invalid {name} arguments: " + ", ".join(
                ".".join(map(str, err["loc"])) + " " + err["type"] for err in exc.errors()[:5])) from exc
        key = (name, json.dumps(args, sort_keys=True))
        if key not in self._cache:
            if name in ("lookup_api", "read_example"):
                knowledge, job_id = self._load_knowledge()
                if name == "lookup_api":
                    matches = _rank(args["query"])[:args["limit"]]
                else:
                    matches = [_ENTRIES[args["api"]]] if args["api"] in _ENTRIES else []
                rows = [{"api": e.name, "signature": knowledge["signatures"][e.name], "usage": e.usage,
                         "import": "import " + module_for(e.name),
                         **({"example": e.example, "official_reference": documentation(e.name)}
                            if name == "read_example" else {})} for e in matches]
                data = {"versions": knowledge["versions"], "matches": rows}
            else:
                if name == "inspect_model":
                    args["selected"] = list(self.selected)
                data, job_id = self._probe(name, args)
            self._cache[key] = {"revision": self.revision, "input_sha256": self.input_sha256,
                                "probe_job_id": job_id, **data}
        return deepcopy(self._cache[key])
