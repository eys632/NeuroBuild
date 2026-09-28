#!/usr/bin/env python3
"""Create two non-customer IFC examples without overwriting existing files."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from ifc_fixtures import build_fixture
from neurobuild.infrastructure.ifc_engine import IfcEngine


def main():
    directory = ROOT / "var/demo"
    directory.mkdir(parents=True, exist_ok=True)
    for name, angle in (("renovation.ifc", 0), ("renovation-rotated.ifc", 90)):
        path = directory / name
        if path.exists():
            print(str(path.relative_to(ROOT)) + ": existing file retained")
            continue
        source = build_fixture(storey_angle_degrees=angle).source()
        IfcEngine().inventory(source)
        with path.open("xb") as stream:
            stream.write(source)
        print(str(path.relative_to(ROOT)) + ": synthetic fixture created; NOT HUMAN VERIFIED")


if __name__ == "__main__":
    main()
