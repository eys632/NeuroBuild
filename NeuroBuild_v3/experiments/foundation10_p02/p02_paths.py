"""Resolve the p02 adapter and existing study modules from this checkout only."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FROZEN = HERE.parent / "foundation10"
HOST = HERE.parent / "foundation10_host"
RECOVERY = HERE.parent / "foundation10_recovery"
RESULTS = HERE.parent / "foundation10_results"
INCIDENT = ROOT / "scripts/implementation_gpu"
LAB = ROOT / "runtime/foundations/10"
P01 = LAB / "s10-20261215-p01"
P02 = LAB / "s10-20261216-p02"
sys.path[:0] = list(map(str, (HERE, FROZEN, RECOVERY, RESULTS, INCIDENT)))
