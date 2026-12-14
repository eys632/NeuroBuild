"""Run the 24 original study 8 unit tests without a historical runtime.

Only the reviewed sources below are admitted. None of their tests need a CAD
process, HTTP client, old answers, or output files.
"""
from collections import Counter
import importlib.util
from pathlib import Path
import unittest

import compat09

PINNED = {
    "evaluate8": "8e7e4b1c0d8ada21863ad54d8c58e648228636b1b9c7e85b2045d36fdd2b75b9",
    "test_equations": "d02dcd0bac5e0c196dfd6a66fed5846fd31053973287eb0fa0570b1d834a9d5c",
    "test_shapes": "bf37b83d417a47897c6351ae8463a12fa595e2b94720a452ac2d46af44522cf2",
    "test_study8": "fe1d6ba9738cc52a381d2375859f1c98c087fc6112e7b27b68e53d2031433c4f",
}


def load_tests(loader, tests, pattern):
    # The additional legacy names stay out of the public packet builder.
    source = Path(compat09.__file__)
    reader = compat09._SourceOnly("legacy_test_adapter", str(source))
    spec = importlib.util.spec_from_file_location(reader.name, source, loader=reader)
    legacy = importlib.util.module_from_spec(spec)
    reader.exec_module(legacy)
    _ = legacy.oracle8
    base = legacy._modules["base8"]
    base.Problem, base.digest, base.Counter = legacy.Problem, legacy.digest, Counter
    for name, expected in PINNED.items():
        path = legacy.F8 / (name + ".py")
        if path.resolve(strict=True) != path or legacy.digest(path.read_bytes()) != expected:
            raise ValueError("Unexpected study 8 regression source: " + name)
        module = legacy._load(8, name)
        if name.startswith("test_"):
            tests.addTests(loader.loadTestsFromModule(module))
    if tests.countTestCases() != 24:
        raise ValueError("Incomplete study 8 test discovery")
    return tests


if __name__ == "__main__":
    unittest.main()
