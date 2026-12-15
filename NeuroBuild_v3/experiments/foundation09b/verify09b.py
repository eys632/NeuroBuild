"""Offline reproducibility check. Regenerate derived files only inside the private scratch directory."""
import argparse
import json
import os
from pathlib import Path
import tempfile

import boundaries09b
import initial09b
import offline09b
import pairs09b
import summary09b
from offline09b import LAB, ORIGINAL, PINS, RUN, parse, read, require, sha

PHASE = 's09b-20261215-p01'
BUDGET_SHA = '5e2c0d639d64b6ad408b052868fdf830fa6c0b470e2cb96675c9b85710a2a7ba'
PARTS = {'pairs': pairs09b, 'offline': offline09b, 'initial': initial09b,
         'boundaries': boundaries09b, 'analysis': summary09b}
TABLES = ('paired.csv','verdicts.csv','relations.json','requests.csv','funnel.csv',
          'edits.csv','measurements.csv','performance.csv','replay.csv','resources.json')


def source_check(source):
    raw = read(source/'review/files.sha256')
    stored = {name: stamp for stamp, name in (line.split('  ',1) for line in raw.decode().splitlines())}
    evidence = {'review/files.sha256': sha(raw), 'freeze/prepared.json': sha(read(source/'freeze/prepared.json', ORIGINAL))}
    for name in TABLES:
        evidence['review/'+name] = sha(read(source/'review'/name, stored[name]))
    checkpoint = f'runs/{RUN}/collector/checkpoint.json'
    evidence[checkpoint] = sha(read(source/checkpoint))
    return evidence


def tree(folder):
    result = {}
    for child in sorted(folder.iterdir()):
        require(not child.is_symlink(), 'symlink in evidence')
        if child.is_dir():
            result.update({child.name+'/'+k: v for k, v in tree(child).items()})
        else:
            result[child.name] = sha(read(child))
    return result


def verify():
    source, run = LAB/'09', LAB/'09b'/PHASE
    for path in (source, run, run/'tmp', *(run/name for name in PARTS)):
        require(path.is_dir() and path.resolve(strict=True) == path, 'unexpected evidence root')
    for name, pin in PINS.items():
        read(run/'precommit'/name, pin)
    budget = parse(read(run/'offline/budget.json', BUDGET_SHA))
    inputs = source_check(source)
    checked = {}
    with tempfile.TemporaryDirectory(dir=run/'tmp', prefix='review-') as scratch:
        for name, module in PARTS.items():
            copy = Path(scratch)/name
            module.run(source, copy)
            expected, observed = tree(run/name), tree(copy)
            require(expected == observed, 'reproduction mismatch '+name)
            checked.update({name+'/'+f: value for f,value in expected.items()})
    require(source_check(source) == inputs, 'source changed')
    return dict(phase=PHASE, prep=RUN, source=inputs, files=checked, reproduced=len(checked),
                bg_budget=budget['bg_limit'], budget_sha=BUDGET_SHA)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    os.umask(0o077)
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
