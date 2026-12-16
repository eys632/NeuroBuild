"""One separate recovery namespace. Never write into the original run."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LAB = ROOT/'runtime/foundations/13_recovery'
RUN = LAB/'s13-20261217-r01'
LIVE = RUN/'live'
sys.path.insert(0, str(HERE.parent/'foundation13'))
import paths13
ORIGINAL = paths13.RUN
sys.path.insert(0, str(HERE))
