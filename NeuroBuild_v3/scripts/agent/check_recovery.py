"""Test startup failure signals without stopping the shared GPU service or the VM."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]


def probe(**values):
    trial = subprocess.run([sys.executable, "-B", "scripts/agent/workbench.py", "--check"],
                           timeout=45, cwd=ROOT, capture_output=True,
                           env={**os.environ,"PYTHONIOENCODING":"utf-8",**values})
    return {"exit":trial.returncode,"result":json.loads(trial.stdout)}


def main():
    wrong_guest = probe(NEUROBUILD_SANDBOX_VM_ID="00000000-0000-0000-0000-000000000000")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as unused:
        # Reserve a non-listening port owned by this check. No host service is changed.
        unused.bind(("127.0.0.1",0))
        no_model = probe(NEUROBUILD_OLLAMA_URL=f"http://127.0.0.1:{unused.getsockname()[1]}")
    restored = probe()
    evidence = dict(wrong_guest=wrong_guest,disconnected_client=no_model,restored=restored)
    path = ROOT/"runtime/autonomous"/("recovery-"+uuid4().hex+".json")
    path.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf8")
    print(path, [v["exit"] for v in evidence.values()])
    if (wrong_guest["exit"] != 1 or "error" not in wrong_guest["result"]["isolation"]
            or no_model["exit"] != 1 or not no_model["result"]["models"]
            or any(row["available"] for row in no_model["result"]["models"])
            or restored["exit"] != 0):
        raise RuntimeError("Unexpected preflight state")


if __name__ == "__main__":
    main()
