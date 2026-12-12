"""One-shot local control after model trials. Source is kept only in the lab archive."""
import sys
import time
from trial import LAB, core, vm, digest, inputs, preflight, save, utc, export, json
from minimal import wrap

def main():
    for arm in ["A","B"]:
        assert json.loads((LAB/arm/"run.json").read_bytes())["finished"]
    root=LAB/"C"
    root.mkdir(exist_ok=True)
    log=dict(start=utc(),safety=preflight())
    for i,case in inputs():
        if sys.argv[1:] and str(i) not in sys.argv[1:]:continue
        record=root/str(i)
        record.mkdir(exist_ok=True)
        path=record/"result.json"
        block=json.loads(path.read_bytes()) if path.exists() else dict(
            **{k:v for k,v in case.items() if k!="input_ifc"},input_sha256=digest(case["input_ifc"]),
            calls=[],attempts=[],authorship="developer",environment=log)
        n=len(block["attempts"])+1
        assert n<=3
        code=(LAB/"reference"/(str(i)+".vm.py")).read_bytes()
        assert all(digest(code)!=a["code_sha256"] for a in block["attempts"])
        (record/f"code-{n}.py").write_bytes(code)
        text=wrap("selection="+repr(case["selected_ids"])+"\n"+code.decode("utf8"))
        (record/f"executed-{n}.py").write_bytes(text.encode())
        t=time.monotonic()
        core.check_isolation()
        result=vm.run_code(text,case["input_ifc"])
        data=dict(runner=result,attempt=n,code_sha256=digest(code),executed_sha256=digest(text.encode()),
                  status=result["status"],elapsed_ms=round(1000*(time.monotonic()-t)),finished=utc())
        if result["status"]=="succeeded":
            data["candidate_sha256"]=digest(vm.read_artifact(result["job_id"],"candidate.ifc"))
            export(f"C-{i}-{n}",data)
        block["attempts"].append(data)
        save(path,block)
        print(i,n,result["status"],result["job_id"],result["stderr"][-500:],result["verification"],flush=True)
if __name__=="__main__":main()
