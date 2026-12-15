"""Resolve the frozen sources relative to this checkout, even under python -I."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FROZEN = HERE.parent / "foundation10"
HOST = HERE.parent / "foundation10_host"
INCIDENT = ROOT / "scripts" / "implementation_gpu"
sys.path[:0] = list(map(str, (HERE, FROZEN, HOST, INCIDENT)))
