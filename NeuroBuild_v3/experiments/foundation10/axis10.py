"""Offline G2 scalar extension. The input is data, with no task or solver hooks."""
import math
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "foundation09"))
try:
    from compat09 import lang, shapes, Problem
    import contract09
finally:
    del sys.path[0]

require = lang.require
AXES = ("X", "Y", "Z")
ALIGN = ("min", "center", "max")
FIELDS = ("base", "offset", "size")


def number(value):
    require(type(value) in (int, float) and abs(value) <= 1_000_000
            and math.isfinite(value), "finite bounded number", "range")
    return value


class _Axis(shapes._Expand):
    def scalar(self, value, path):
        if type(value) is not dict:
            return super().scalar(value, path)
        record = dict(path=path, raw=value, connection="unresolved")
        self.trace["placements"].append(record)
        require(set(value) == {"op", "axis", "align", *FIELDS} and value["op"] == "place",
                "place fields")
        axis, align = value["axis"], value["align"]
        require(axis in AXES and align in ALIGN, "axis or alignment")
        component = re.search(r"\[(\d)\]$", path)
        require(not component or axis == AXES[int(component[1])], "vector axis mismatch", "types")
        # Check all three arguments, including size for min where it contributes
        # no arithmetic. Never synthesize a zero coefficient or a predicate.
        first = len(self.rows)
        args = {}
        for field in FIELDS:
            self.trace["at"] = f"{path}.{field}"
            x = value[field]
            require(type(x) in (str, int, float), "non-scalar place operand", "types")
            before = len(self.rows)
            arg = super().scalar(x, self.trace["at"])
            if type(arg) is str:
                if len(self.rows) == before:
                    require(arg[1:] in self.numbers, "unknown place operand", "types")
            else:
                number(arg)
                require(field != "size" or arg > 0, "nonpositive size", "range")
            args[field] = arg
        self.trace["at"] = path
        target = self.append("+", [args["base"], args["offset"]], path)
        start = target
        if align != "min":
            length = args["size"]
            if align == "center":
                length = self.append("/", [length, 2], path)
            start = self.append("-", [target, length], path)
        require(len(self.rows) - first <= 16, "place expansion operation limit", "expansion")
        batch = self.trace["map"][first:]
        auto = {r["id"] for r in batch}
        refs = {k for r in batch for k in r["refs"]} | set(shapes._refs(list(args.values())))
        record.update(operands=args, refs=sorted(refs-auto), target=target, result=start,
                      expanded=[r["id"] for r in batch], first=first)
        return start


def _connect(trace, outputs, rows):
    # Map expanded identifiers back to exact F2 field paths, even for
    # nested operations whose source and destination row indices differ.
    uses = {}
    for i, (key, (op, *args)) in enumerate(rows):
        trace["map"][i]["f2"] = f"$[{i}]"
        for field, arg in zip(lang.SPECS[op][1].split(), args, strict=True):
            path = f"$[{i}].{field}"
            for j, x in enumerate(arg if type(arg) is list else [arg]):
                if type(x) is str:
                    uses.setdefault(x, []).append(path+f"[{j}]" if type(arg) is list else path)
    for row in trace["map"]:
        row["uses"] = uses.get("@"+row["id"], [])
    reaches = {key: {key} for key in outputs}
    guards = set()
    tools = {}
    for row in reversed(trace["map"]):
        key = row["id"]
        names = reaches.get(key, set())
        row.update(outputs=sorted(names), comparison=key in guards or row["op"] in lang.GUARD,
                   tools=sorted(tools.get(key, set())))
        for ref in row["refs"]:
            reaches.setdefault(ref, set()).update(names)
            tools.setdefault(ref, set()).update(row["tools"])
            if row["comparison"]:
                guards.add(ref)
        if row["op"] == "cut":
            tools[row["refs"][1]].add(key)
    by_id = {r["id"]: r for r in trace["map"]}
    for record in trace["placements"]:
        result = by_id[record["result"][1:]]
        record.update(uses=result["uses"], outputs=result["outputs"], comparison=result["comparison"],
                      tools=result["tools"], connection=(
                          "output" if result["outputs"] else
                          "comparison_only" if result["comparison"] else "unused"))


def compile_axis(text, inputs, outputs, trace):
    """Same validation boundaries as G2. Read trace together with F2 on every edit."""
    trace.clear()
    trace.update(parsed=False, bound=False, expanded=False, inline=0, nested=0,
                 commands=0, bytes=0, map=[], expressions=[], placements=[], at="",
                 reason="", stage="", limit="", inputs=sorted(inputs))
    try:
        require(type(text) is str, "G text")
        if len(text) > shapes.LIMIT or len(text.encode()) > shapes.LIMIT:
            trace["limit"] = "source_bytes"
            raise Problem("syntax", "response limit")
        source = lang.parse("F2", text)
        trace.update(parsed=True, source_commands=len(source))
        gen = _Axis("G2", source, inputs, outputs, trace)
        for i, (name, (op, *args)) in enumerate(source):
            gen.operation(name, op, args, f"$[{i}]")
        trace["at"] = ""
        rows = lang.bind(gen.rows, inputs, outputs)
        trace["bound"] = True
        rendered = lang.emit("F2", rows)
        trace["bytes"] = len(rendered.encode())
        if trace["bytes"] > shapes.LIMIT:
            trace["limit"] = "expanded_bytes"
            raise Problem("expansion", "expanded G exceeds 24576 bytes")
        require(lang.parse("F2", rendered) == rows, "F2 round trip")
        _connect(trace, outputs, rows)
        trace.update(expanded=True, stage="ok")
        return rows
    except Problem as exc:
        if str(exc) == "expected 1..64 commands":
            trace["limit"] = "source_commands"
        trace.update(stage=exc.stage, reason=str(exc).encode(errors="backslashreplace").decode())
        raise
    except (UnicodeError, RecursionError, OverflowError) as exc:
        trace.update(stage="syntax", reason=type(exc).__name__)
        raise Problem("syntax", trace["reason"]) from None


def _sizes(rows, trace, record, resolve):
    """Evidence about commanded spans only. Never infer a missing object or adjust its size."""
    result, axis = record["result"], AXES.index(record["raw"]["axis"])
    for name, (op, *args) in rows:
        if op not in ("rect", "circle"):
            continue
        if args[0][axis] != result:
            continue
        for j, (key, (kind, *body)) in enumerate(rows):
            if kind != "extrude" or body[0] != "@"+name:
                continue
            vector = list(map(resolve, body[1]))
            item = trace["map"][j]
            meta = dict(profile=name, extrude=key, vector=vector, outputs=item["outputs"],
                        tools=item["tools"], size_match=None, direction=None)
            # Only simple orthogonal sweeps have directly comparable spans.
            length = None
            if op == "rect" and vector[:2] == [0, 0]:
                length = resolve(args[axis+1]) if axis < 2 else vector[2]
            if op == "circle" and all(vector[d] == resolve(args[1][d]) == 0
                                      for d in range(3) if d != axis):
                length = vector[axis]
            if length is not None:
                size = resolve(record["operands"]["size"])
                meta.update(command_size=abs(length), direction="+" if length > 0 else "-",
                            size_match=math.isclose(abs(length), size, rel_tol=0, abs_tol=1e-9))
            yield meta


def inspect_edit(rows, trace, inputs):
    """Numeric check only. A domain error is never a valid rejection of an invalid edit."""
    require(trace["expanded"] and sorted(inputs) == trace["inputs"], "edit input schema", "types")
    values = {k: number(v) for k, v in inputs.items()}
    flags = lang.inspect_values(rows, values)

    def resolve(x):
        return values[x[1:]] if isinstance(x, str) else x

    for name, (op, *args) in rows:
        if op in lang.MATH:
            values[name] = number(lang.MATH[op](*map(resolve, args)))
        elif op in ("sin", "cos"):
            fn = math.sin if op == "sin" else math.cos
            values[name] = number(fn(math.radians(resolve(args[0]))))
    observations = []
    for record in trace["placements"]:
        parts = {k: resolve(v) for k, v in record["operands"].items()}
        require(parts["size"] > 0, "nonpositive size", "range")
        observations.append(dict(path=record["path"], **parts, target=resolve(record["target"]),
                                 start=resolve(record["result"]),
                                 spans=list(_sizes(rows, trace, record, resolve))))
    return dict(numbers=values, comparisons=flags, placements=observations)
