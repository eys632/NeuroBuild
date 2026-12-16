"""Paths for the offline, append-only study 12 supplement."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = '835c3f7b4ac87968db33fcc38e14fb2b452819af'
SEAL = '5e40b9022f12dd59041f76b5ed1c08ed508755d641a63b56b0e8e9c3af2d179c'
RESULT = '375b0492a3628e41722493c9761d205e08ab4c074e643cd24a273a0adf94d9b0'
ORIGINAL = ROOT/'runtime/foundations/12/s12-20261217-p01'
RUN = ROOT/'runtime/foundations/12b/s12b-20261217-p01'
sys.path.insert(0, str(HERE.parent/'foundation12'))
import paths12
sys.path.insert(0, str(HERE))
