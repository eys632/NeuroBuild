"""Post-run only. No application imports or network services."""
import argparse
from pathlib import Path
import subprocess
import tempfile


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("stage", choices=["build", "check", "archive-test", "preview"])
    stage = cli.parse_args().stage
    here = Path(__file__).resolve().parent
    root = here.parents[2]
    node = root/".tools/node-v22.21.1-win-x64/node.exe"
    out = root/"runtime/generalization/experiment17/viewer"
    out.mkdir(exist_ok=True)
    if out.resolve() != out:
        raise ValueError("viewer directory redirected")
    with tempfile.TemporaryDirectory(prefix="dom-", dir=out) as temporary:
        subprocess.run([str(node),str(here/"build.mjs"),stage,temporary],check=True,cwd=root)


if __name__ == "__main__":
    main()
