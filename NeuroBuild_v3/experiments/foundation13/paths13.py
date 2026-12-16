"""Private study 13 root. Prior study modules are read-only dependencies."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = 'a8836fc30f202dd4731f26698624b86d7fcfa697'
LAB = ROOT/'runtime/foundations/13'
RUN = LAB/'s13-20261217-p01'
sys.path.insert(0, str(HERE.parent/'foundation12b'))
import paths12b
sys.path.insert(0, str(HERE))
