"""Single, offline review document. No IFC parsing or serving on the host."""
import argparse
from pathlib import Path
import subprocess
import tempfile


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("stage", choices=("build", "check", "archive-test", "preview"))
    stage = cli.parse_args().stage
    here = Path(__file__).resolve().parent
    root = here.parents[1]
    node = root/".tools/node-v22.21.1-win-x64/node.exe"
    out = root/"runtime/generalization/experiment18/review"
    out.mkdir(exist_ok=True)
    if out.resolve() != out:
        raise ValueError("redirected review directory")
    with tempfile.TemporaryDirectory(prefix="dom-", dir=out) as temporary:
        subprocess.run([str(node), str(here/"view.mjs"), stage, temporary], check=True, cwd=root)
        if stage != "archive-test":
            # Use the trusted local source only, never execute text from a report.
            if __package__:
                from .recount import load, recount
            else:
                from recount import load, recount
            source = load(out.parent/"summary/data.json")
            record = load((Path(temporary) if stage == "preview" else out)/"index.html")
            if record["recount"] != (here/"recount.py").read_bytes().decode("utf8"):
                raise ValueError("embedded counter source mismatch")
            if any(record[k] != source[k] for k in ("main","repair","comparison")):
                raise ValueError("mismatched review data")
            if recount(record) != recount(source):
                raise ValueError("different totals in the document")
            print("Embedded JSON rows and standalone recount verified")


if __name__ == "__main__":
    main()
