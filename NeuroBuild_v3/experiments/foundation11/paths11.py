"""Study-local import roots. No device or service access on import."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
F = HERE.parent / 'foundation10'
X = HERE.parent / 'foundation10_p02'
T = ROOT / 'scripts' / 'implementation_gpu'
LAB = ROOT / 'runtime' / 'foundations' / '11'
RUN = LAB / 's11-20261217-p01'
sys.path[:0] = list(map(str, (HERE, F, X, T)))
