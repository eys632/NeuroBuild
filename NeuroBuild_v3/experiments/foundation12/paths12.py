"""Study 12 has one private tree, separate from its read-only dependencies."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PREVIOUS = HERE.parent / 'foundation11'
LAB = ROOT / 'runtime/foundations/12'
RUN = LAB / 's12-20261217-p01'
OLD = LAB.parent / '11/s11-20261217-p01'
sys.path.insert(0, str(PREVIOUS))
import paths11
sys.path.insert(0, str(HERE))
