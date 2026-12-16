"""Exploratory only. Describe errors in fixed judgments without proposing a new score."""
from collections import Counter
import json
import os
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths11 import RUN
from evidence11 import publish
from grade11 import close
from stage10 import encode, source, require, sha

# Absolute coordinate of the starting face of each parent in the cited brief.
ORIGINS = {1: -450, 2: 120, 3: -240, 4: -540, 5: -180, 6: 70}


def errors(row, truth):
    values = row['states']
    if not row['evaluable']:
        return dict(available=False, reason=row['reason'])
    selected = {}
    for k, v in truth.items():
        selected.setdefault(tuple(v['inputs'].items()), k)
    differences = [values[k][side]-truth[k][side] for k in selected.values() for side in ('lo', 'hi')]
    constant = all(close(v, differences[0]) for v in differences)
    origin = ORIGINS[row['family']]
    return dict(available=True, constant_shift=constant and not close(differences[0], 0),
                initial_opposite=all(close(values['start'][k]-truth['start'][k], -origin) for k in ('lo', 'hi')),
                opposite_origin=all(close(x, -origin) for x in differences),
                displacement=differences[0] if constant else None,
                coincident=[k for k in selected.values() if values[k]['ok']],
                width_ok=row['size_all'], start_ok=row['lo_all'])


def analyze(data, truth):
    details, arms, types, matched = {}, {}, {}, {}
    for row in data['rows']:
        f, i, s, a = (row[k] for k in ('family', 'intent', 'seed', 'arm'))
        err = errors(row, truth[str(f)][i])
        details[row['key']] = err
        arms.setdefault(a, Counter()).update(k for k, v in err.items() if v is True)
        types.setdefault(str(f)+i, Counter()).update(k for k, v in err.items() if v is True)
        matched.setdefault((f, s, a), {})[i] = row
    equal = []
    for key, pair in matched.items():
        a, b = pair['a'], pair['b']
        if all(r['evaluable'] for r in (a, b)) and all(
                close(a['states'][k][side], b['states'][k][side])
                for k in a['states'] for side in ('lo', 'hi')):
            equal.append(key)
    return dict(arms=arms, types=types, identical_pairs=equal, details=details)


def main():
    os.umask(0o077)
    raw = source(RUN/'primary.json')
    require(source(RUN/'replay.json') == raw and sha(raw) == json.loads(source(RUN/'audit.json'))['sha256'],
            'unaudited results')
    data = json.loads(raw)
    freeze = source(RUN/'frozen/freeze.json')
    truth = source(RUN/'frozen/truth.json')
    require(sha(freeze) == data['seal'] and sha(truth) == json.loads(freeze)['files']['truth.json'], 'truth')
    result = analyze(data, json.loads(truth))
    publish('exploratory.json', encode(result))
    print(json.dumps({k: v for k, v in result.items() if k != 'details'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
