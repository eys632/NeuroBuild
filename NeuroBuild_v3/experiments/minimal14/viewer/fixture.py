"""Local UI fixture from sealed study 13. No calls to the VM or models."""
from experiments.minimal14.aggregate import OLD, LAB, collect, once


def main():
    summary, tables = collect(OLD, "ABCDE")
    for name in ("jobs", "metrics", "attempts", "review_chain"):
        path = LAB / "viewer-test" / "tables" / (name + ".json")
        once(path, summary if name == "metrics" else tables[name])


if __name__ == "__main__":
    main()
