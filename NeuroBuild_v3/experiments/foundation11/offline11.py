"""Run the public test suite without historical runtime files or any service."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths11 import HERE, RUN
import briefs10
import plan11


def public_fixtures():
    data = {}
    for f in range(1, 7):
        for i in 'ab':
            row = briefs10.public(f, i)
            data[str(f)+i] = dict(quote=row['request'], inputs=row['inputs'])
    return data


if __name__ == '__main__':
    os.umask(0o077)
    tmp = RUN/'tmp'
    if tmp.resolve() != tmp:
        raise ValueError('redirected test path')
    tmp.mkdir(parents=True, exist_ok=True, mode=0o700)
    tests = unittest.defaultTestLoader.discover(str(HERE))
    # Offline only. The separate operator test run verifies all 72 historical files.
    with patch.object(plan11, 'originals', public_fixtures):
        ok = unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful()
    raise SystemExit(0 if ok else 1)
