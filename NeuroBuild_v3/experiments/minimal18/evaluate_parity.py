"""VM-only parity check on the sealed research-17 public development archive."""
from .evaluate_guest import evaluator, annotation, main_probe, fifteen, edit_mask
from .protocol import LAB, OLD, HERE, digest, read, write, ready
from experiments.minimal14.transfer import require


def historical():
    ready()
    target = LAB/"evaluation/parity"
    registry = read(OLD/"frozen.json")
    require(digest((OLD/"frozen.json").read_bytes()) == (OLD/"frozen.sha256").read_text(),
            "17 frozen identity")
    rows = []
    for item in registry["order"]:
        key, case = item["key"], item["case"]
        main = isinstance(case, int)
        log = read(OLD/"jobs"/item["job_id"]/"result.json")
        prepared = OLD/"views/base" if main else OLD/"transfer/baseline"/case
        original = read(prepared/"measured.json")
        require(digest((prepared/"candidate.ifc").read_bytes()) == original["sha256"] ==
                log["input_sha256"], "prior base")
        rule = annotation(case)
        require(not rule["required"] or rule["quote"] in log["request"], "purpose citation")
        results = read((OLD if main else OLD/"transfer")/"evaluation"/(key+".json"))
        for t in log["attempts"]:
            if not t.get("candidate_sha256"):
                continue
            n = t["attempt"]
            view = OLD/"views"/f"{key}-{n}"
            candidate = (view/"candidate.ifc").read_bytes()
            m = read(view/"measured.json")
            require(t["candidate_sha256"] == digest(candidate) == m["sha256"], "prior candidate")
            program = main_probe(original["roots"]) if main else fifteen.guest_source(original["roots"], edit_mask(case))
            require(digest(program.encode()) == m.get("program_sha256", m.get("program")), "prior measurement source")
            after = evaluator(case, original, m, log["selected_ids"], candidate, target/view.name)
            attempt, = [r for r in results["attempts"] if r["attempt"] == n]
            before = attempt["checks"] if main else attempt
            require(all(before[k] == v for k,v in after["grade"].items()), "legacy score drift "+view.name)
            rows.append(dict(view=view.name, frozen=attempt["outcome"], parity=True,
                             job_id=after["job_id"], duration_ms=after["duration_ms"],
                             purpose=after["purpose"], judgment_sha256=digest((target/view.name/"judgment.json").read_bytes())))
            print(f"{len(rows)} {view.name} parity", flush=True)
    require(len(rows) == len(list((OLD/"views").glob("*-*/measured.json"))), "17 incomplete")
    write(target/"index.json", dict(policy_sha256=digest((HERE/"purpose.py").read_bytes()), rows=rows))


if __name__ == "__main__":
    historical()
