"""Local-only integration between one installed Ollama model and the Phase 1 runner."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from time import monotonic, sleep
from uuid import uuid4

from . import agent_evaluation, sandbox_runner as sandbox
from .agent_api_knowledge import ENTRIES, module_for
from .agent_tools import AgentTools, TOOL_SCHEMAS, ToolError
from .model_gateway import ModelGateway


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "runtime" / "agent-experiments"
PROMPT = Path(__file__).with_name("agent_prompt.md").read_text(encoding="utf-8")
OPTIONS = {"temperature": 0.2, "top_p": 0.9, "num_ctx": 32768}
VM_ID = "98bd03b2-a119-45ce-a798-ee0af4b4c9a6"
MAX_LOOKUPS = 8
SOURCE_BLOCK = re.compile(r"\s*```python[ \t]*\r?\n(.*?)\r?\n```\s*", re.I | re.S)


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def save(path: Path, value: dict) -> None:
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        # On Windows even brief read-only access without FILE_SHARE_DELETE can
        # block atomic publication. Never truncate or rewrite the live file.
        for attempt in range(6):
            try:
                os.replace(tmp, path)
                break
            except PermissionError as exc:
                if getattr(exc, "winerror", None) not in (5, 32, 33) or attempt == 5:
                    raise
                sleep(0.02 * 2**attempt)
    finally:
        tmp.unlink(missing_ok=True)


def preflight() -> dict:
    dev = sandbox.SANDBOX_ROOT / "dev-ssh"
    configured = (sandbox.SANDBOX_ROOT / "vm-id.txt").read_text(encoding="utf-8-sig").strip().lower()
    if configured != VM_ID or os.getenv(sandbox.VM_ID_VARIABLE, "").strip().lower() not in ("", VM_ID):
        raise RuntimeError("Configured VM differs from the approved Phase 1 guest.")
    if (dev / "network-state.json").exists() or any((dev / "identity").iterdir()):
        raise RuntimeError("Development SSH state or identity is present.")
    audits = sorted(dev.glob("network-audit-*.jsonl"))
    event = json.loads(audits[-1].read_text(encoding="utf-8-sig").splitlines()[-1]) if audits else {}
    if (event.get("vm"), event.get("mode"), event.get("outcome")) != (
        "NeuroBuild-Sandbox", "Remove", "removed; zero VM network adapters verified"
    ):
        raise RuntimeError("Missing final Hyper-V adapter removal evidence.")
    reply = sandbox.sandbox_status()
    if reply["status"] != "ready":
        raise RuntimeError(reply["detail"])
    return {"vm_id": VM_ID, "broker": reply["detail"], "teardown": event,
            "dev_identity_absent": True, "limits": sandbox.RunLimits().request(), "checked_at": utc()}


class LocalModel:
    def __init__(self, name: str):
        self.gateway = ModelGateway()
        tags = self.request("/api/tags")["models"]
        tag = next((item for item in tags if item["name"] == name), None)
        if not tag:
            raise ValueError("The requested local model is not installed.")
        show = self.request("/api/show", {"model": name})
        self.identity = {"name": name, "digest": tag["digest"], "size_bytes": tag["size"],
                         "quantization": tag["details"]["quantization_level"],
                         "parameters": tag["details"]["parameter_size"], "capabilities": show["capabilities"],
                         "thinking_controls": show.get("thinking"),
                         "ollama_version": self.request("/api/version")["version"],
                         "installed_models": [t["name"] for t in tags], "options": OPTIONS}

    def request(self, path: str, body=None):
        with self.gateway.request(path, 180, body) as response:
            data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("Ollama response exceeded the transport limit")
        return json.loads(data)

    def chat(self, messages, seed, budget, schema=None):
        body = {"model": self.identity["name"], "messages": messages, "stream": False,
                "keep_alive": "10m", "options": {**OPTIONS, "seed": seed, "num_predict": budget}}
        if schema:
            body["format"] = schema
            body["think"] = False
        start = monotonic()
        reply = self.request("/api/chat", body)
        wall_ms = round((monotonic() - start) * 1000)
        if reply.get("done") is not True or reply.get("model") != self.identity["name"]:
            raise ValueError("Incomplete or mismatched Ollama response")
        # The installed model can require thinking even when think=False. Never persist
        # partial content, unstructured streams, or the optional separate thinking field.
        public = reply["message"]["content"] if reply.get("done_reason") == "stop" else ""
        if not isinstance(public, str):
            raise ValueError("Missing assistant content")
        if schema:
            try:
                envelope = json.loads(public)
                if not isinstance(envelope, dict) or set(envelope) != set(schema["required"]):
                    public = ""
            except (TypeError, ValueError):
                public = ""
        else:
            final = public.rpartition("</think>")[-1]
            # Only expose a complete, uniquely framed final answer from this model.
            if (SOURCE_BLOCK.fullmatch(final) and final.count("```") == 2):
                public = final
            elif re.fullmatch(r"NEED_INFO: [^\n<>]{1,350}\s*", final):
                public = final
            else:
                public = ""
        if re.search(r"</?think>", public, flags=re.I):
            public = ""
        metrics = {key: reply.get(key) for key in ("done_reason", "eval_count", "eval_duration",
                   "total_duration", "load_duration", "prompt_eval_count", "prompt_eval_duration")}
        metrics["wall_ms"] = wall_ms
        resident = next((m for m in self.request("/api/ps")["models"]
                         if m["digest"] == self.identity["digest"]), None)
        if not resident:
            raise ValueError("Resident model digest differs from the installed model")
        metrics.update({"vram_bytes": resident.get("size_vram"), "context_length": resident.get("context_length")})
        return public, metrics


def plan_schema(names=None, minimum=0):
    calls = [{"type": "object", "properties": {"name": {"const": name}, "arguments": schema},
              "required": ["name", "arguments"], "additionalProperties": False}
             for name, schema in TOOL_SCHEMAS.items() if names is None or name in names]
    return {"type": "object", "properties": {"plan": {"type": "string"},
            "calls": {"type": "array", "minItems": minimum, "maxItems": MAX_LOOKUPS, "items": {"anyOf": calls}}},
            "required": ["plan", "calls"], "additionalProperties": False}


class StageError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status = status


def extract_code(response: str) -> str:
    if response.startswith("NEED_INFO: "):
        raise StageError("generation_failed", response.strip())
    match = SOURCE_BLOCK.fullmatch(response)
    if match is None or response.count("```") != 2:
        raise StageError("format_error", "No complete public Python source block.")
    code = match[1] + "\n"
    if "\x00" in code or not code.strip() or len(code.encode()) > sandbox.MAX_CODE:
        raise StageError("format_error", "Invalid Python source size.")
    return code


class Trial:
    def __init__(self, model, case_id, case, repeat, batch_id, seed):
        approved = agent_evaluation.prepare_cases()[case_id]
        if (digest(case["input_ifc"]) != approved["input_sha256"] or case["revision"] != approved["revision"]
                or list(case["selected_ids"]) != list(approved["selected_ids"])):
            raise ValueError("The experimental runner requires a pinned synthetic source and revision.")
        self.model, self.case, self.seed = model, case, seed
        job_id = str(uuid4())
        self.path = ARCHIVE / job_id
        self.path.mkdir(parents=True)
        self.record = {"job_id": job_id, "attempt_id": str(uuid4()), "batch_id": batch_id,
                       "case_id": case_id, "repeat": repeat, "request": case["request"],
                       "revision": case["revision"], "input_sha256": digest(case["input_ifc"]),
                       "selected_ids": list(case["selected_ids"]), "conditions": case["conditions"],
                       "model": dict(model.identity), "seed": seed, "created_at": utc(), "status": "pending",
                       "custom_request": case.get("custom_request", False),
                       "plan": "", "tools": [], "model_calls": [], "raw_response": "", "code": "",
                       "code_sha256": None, "runner": None, "candidate_sha256": None, "validation": None,
                       "model_ms": 0, "execution_ms": 0, "error": None}
        self.persist()

    def persist(self):
        save(self.path / "attempt.json", self.record)

    def ask(self, messages, stage, budget, schema=None):
        save(self.path / (stage + ".request.json"), {"messages": messages, "schema": schema,
             "seed": self.seed, "options": {**OPTIONS, "num_predict": budget},
             "thinking_control": False if schema else "model_default"})
        try:
            content, metrics = self.model.chat(messages, self.seed, budget, schema)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as error:
            raise StageError("model_failed", str(error)) from error
        self.record["model_calls"].append({"stage": stage, "public_response": content, **metrics})
        self.record["model_ms"] += metrics["wall_ms"]
        speed = round(metrics["eval_count"] * 1e9 / metrics["eval_duration"], 2) if metrics["eval_duration"] else None
        self.record["model"].update({"tokens_per_second": speed, "vram_bytes": metrics["vram_bytes"],
                                     "context_length": metrics["context_length"]})
        if stage == "submit_code":
            self.record["raw_response"] = content
        self.persist()
        if metrics["done_reason"] == "length":
            raise StageError("generation_failed", "The model exhausted its response token budget.")
        return content

    def lookup(self, tools, name, args, origin):
        event = {"name": name, "arguments": args, "origin": origin}
        self.record["tools"].append(event)
        try:
            if name not in TOOL_SCHEMAS or not isinstance(args, dict):
                raise ValueError("Invalid tool or arguments.")
            result = tools.call(name, args)
            event["result"] = result
        except (ToolError, ValueError, OSError, RuntimeError) as exc:
            event["error"] = str(exc)
            raise StageError("tool_failed", str(exc)) from exc
        finally:
            self.persist()
        return result

    def generate(self):
        case, rec = self.case, self.record
        tools = AgentTools(case["input_ifc"], case["revision"], case["selected_ids"])
        summary = self.lookup(tools, "inspect_model", {}, "initial_context")
        # Verify the installed catalogue in the guest before advertising its independent primitives.
        knowledge = self.lookup(tools, "lookup_api", {"query": "ifcopenshell.open", "limit": 1}, "initial_context")
        material = {"user_request": case["request"], "conditions": case["conditions"],
                    "selected_ids": list(case["selected_ids"]), "model_summary": summary,
                    "versions": knowledge["versions"],
                    "library_reference": [{"api": e.name, "import": "import " + module_for(e.name),
                                           "primitive_example": e.example} for e in ENTRIES],
                    "tools": TOOL_SCHEMAS}
        def turn(data):
            return {"role": "user", "content": json.dumps(data, ensure_ascii=False, separators=(",", ":"))}
        messages = [{"role": "system", "content": PROMPT}, turn(material)]
        for number in (1, 2):
            names = ("query_objects", "inspect_object") if number == 1 else tuple(TOOL_SCHEMAS)
            messages.append(turn({"stage": "discovery", "round": number,
                "allowed_tools": names, "instruction": ("Choose at least one scoped BIM query to locate the relevant IFC elements or inspect the provided selection, units, positions and relationship evidence."
                if number == 1 else "Inspect objects identified in the first round as needed. Look up the exact APIs and individual examples needed for the task. An empty list finishes discovery.")}))
            raw = self.ask(messages, f"discovery_{number}", 1600, plan_schema(names, 1 if number == 1 else 0))
            try:
                plan = json.loads(raw)
                if not isinstance(plan["plan"], str) or not isinstance(plan["calls"], list) or len(plan["calls"]) > MAX_LOOKUPS:
                    raise ValueError("Invalid discovery envelope.")
                if ((number == 1 and not plan["calls"]) or set(plan) != {"plan", "calls"}
                        or not all(isinstance(c, dict) and set(c) == {"name","arguments"}
                                   and c["name"] in names for c in plan["calls"])):
                    raise ValueError("Invalid discovery call.")
            except (ValueError, TypeError, KeyError) as exc:
                raise StageError("format_error", str(exc)) from exc
            rec["plan"] += ("\n" if rec["plan"] else "") + plan["plan"]
            messages.append({"role": "assistant", "content": raw})
            if not plan["calls"]:
                break
            observations = [{"name": c["name"], "arguments": c["arguments"],
                             "result": self.lookup(tools, c["name"], c["arguments"], "model")}
                            for c in plan["calls"]]
            messages.append(turn({"read_only_results": observations}))
        messages.append(turn({"stage": "submit_code", "instruction":
            "Return the complete Python program in one fenced python block. Include the exact imports for every callable you use; importing the parent package does not load its submodules. Honor the types and units actually observed. Read the provided IFC and write /work/candidate.ifc."}))
        raw = self.ask(messages, "submit_code", 16384)
        return extract_code(raw)

    def run(self, validate):
        rec = self.record
        stage = "preflight_failed"
        try:
            rec["preflight"] = preflight()
            stage = "tool_failed"
            code = self.generate()
            content = code.encode("utf-8")
            rec.update({"code": code, "code_sha256": digest(content)})
            (self.path / "code.py").write_bytes(content)
            rec["tools"].append({"name": "submit_code", "arguments": {"sha256": digest(content)},
                                 "result": {"bytes": len(content)}, "origin": "model_submission"})
            self.persist()
            stage = "preflight_failed"
            rec["execution_preflight"] = preflight()
            stage = "python_failed"
            runner = sandbox.run_code(code, self.case["input_ifc"], limits=sandbox.RunLimits())
            rec.update({"runner": runner, "execution_ms": runner["duration_ms"]})
            rec["tools"].extend([{"name": "run_code", "arguments": {"sha256": digest(content)},
                                  "result": {"job_id": runner["job_id"]}, "origin": "executor"},
                                 {"name": "get_execution_result", "arguments": {"job_id": runner["job_id"]},
                                  "result": {k: runner.get(k) for k in ("status","verification","resource_violation")},
                                  "origin": "executor"}])
            if runner["status"] != "succeeded" or not runner["artifact_available"]:
                status = "ifc_failed" if runner["verification"]["status"] == "failed" else "python_failed"
                if re.search(r"(?m)^(SyntaxError|IndentationError|TabError):", runner["stderr"] or ""):
                    status = "format_error"
                raise StageError(status, runner.get("stderr") or runner.get("error") or runner["verification"].get("detail") or runner["status"])
            stage = "ifc_failed"
            candidate = sandbox.read_artifact(runner["job_id"], "candidate.ifc")
            rec["candidate_sha256"] = digest(candidate)
            self.persist()
            stage = "validation_failed"
            if validate is None:
                rec["validation"] = {"passed": None, "detail": "No predeclared requirements oracle for this custom request."}
                rec["status"] = "requirements_unassessed"
                return rec
            rec["validation"] = validate(rec["case_id"], self.case, candidate)
            if rec["validation"].get("evaluation_error"):
                raise StageError("validation_failed", rec["validation"]["evaluation_error"])
            if not rec["validation"]["passed"]:
                raise StageError("requirements_failed", "Independent architectural requirements did not all pass.")
            rec["status"] = "passed"
        except StageError as exc:
            rec.update({"status": exc.status, "error": str(exc)[:8192]})
        except Exception as exc:
            rec.update({"status": stage, "error": f"{type(exc).__name__}: {exc}"[:8192]})
        finally:
            rec["finished_at"] = utc()
            self.persist()
        return rec
