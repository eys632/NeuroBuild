"""Read-only verification and unconditional origin shift of the study 11 evidence."""
import csv
import io
import json
import os
import sys
from pathlib import Path

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths12 import OLD, RUN
from grade11 import close
import ledger11
import run11
import stats11
from stage10 import encode, require, sha, source

FREEZE = 'a800a7aef19c7ecd95d0acdedb8dbe0fdd346d628c89adba518a50c42957062c'
RESULT = '2b4098b7aaa00d2b7dd61b0e6736802c4cbd62152073ae0209fe0b91bb671a8a'
# Initial coordinates in the cited scene, same for both intentions and all responses.
ORIGIN = dict(enumerate((-450, 120, -240, -540, -180, 70), 1))


def verify():
    raw = source(OLD/'primary.json')
    require(sha(raw) == RESULT and raw == source(OLD/'replay.json'), 'study 11 score pair')
    seal, plan, truth = run11.read_seal()
    require(seal == FREEZE, 'study 11 seal')
    records = ledger11.read_complete(OLD/'live', seal, plan)
    rows = stats11.score(records, truth)
    require(raw == encode(dict(seal=seal, rows=rows, summary=stats11.summary(rows))), 'study 11 raw drift')
    csv_rows = csv.DictReader(io.StringIO(source(OLD/'states.csv').decode('utf-8-sig')))
    for row in rows:
        targets = truth[str(row['family'])][row['intent']]
        for name, pred in row['states'].items():
            saved = next(csv_rows)
            require(saved['key'] == row['key'] and saved['state'] == name
                    and json.loads(saved['inputs']) == targets[name]['inputs']
                    and all(saved[side] == ('' if pred[side] is None else str(pred[side]))
                            and saved['expected_'+side] == str(targets[name][side]) for side in ('lo', 'hi')),
                    'state table drift')
    require(next(csv_rows, None) is None, 'extra state')
    return rows, truth


def displacements(states, truth):
    def change(row, initial):
        return [row[k]-initial[k] for k in ('lo', 'hi')]
    out = {}
    for k, target in truth.items():
        expected = change(target, truth['start'])
        submitted = change(states[k], states['start']) if states[k]['lo'] is not None and states['start']['lo'] is not None else None
        out[k] = dict(expected=expected, submitted=submitted,
                      ok=submitted is not None and all(close(a, b) for a, b in zip(expected, submitted)))
    return out


def equal_intervals(left, right):
    return all(left[k]['lo'] is not None and right[k]['lo'] is not None
               and all(close(left[k][d], right[k][d]) for d in ('lo', 'hi')) for k in left)


def analyze(rows, truth):
    details, matched = {}, {}
    for row in rows:
        f, i, arm, seed = (row[k] for k in ('family', 'intent', 'arm', 'seed'))
        origin = ORIGIN[f]
        fixed = truth[str(f)][i]
        moved, unique = {}, {}
        for k, state in row['states'].items():
            ends = {d: None if state[d] is None else state[d]+origin for d in ('lo', 'hi')}
            ok = all(ends[d] is not None and close(ends[d], fixed[k][d]) for d in ends)
            moved[k] = dict(**ends, ok=ok)
            token = tuple(fixed[k]['inputs'].items())
            require(unique.setdefault(token, moved[k]) == moved[k], 'restoration mismatch')
        require(len(unique) == 8 and len(moved) == 13, 'edit tree')
        deltas = displacements(row['states'], fixed)
        require(deltas == displacements(moved, fixed) or all(
            all(close(a, b) for a, b in zip(deltas[k]['submitted'], d['submitted']))
            for k, d in displacements(moved, fixed).items()), 'translation changed increments')
        record = dict(origin=origin, available=row['evaluable'], initial=moved['start']['ok'],
                      final=all(v['ok'] for v in moved.values()), states=moved, delta=deltas,
                      changes_ok=all(v['ok'] for v in deltas.values()))
        details[row['key']] = record
        matched.setdefault((arm, f, seed), {})[i] = record
    arms = {}
    for a in 'ABCD':
        pairs = {(f, seed): p for (arm, f, seed), p in matched.items() if arm == a}
        trials = [r for pair in pairs.values() for r in pair.values()]
        require(len(pairs) == 18 and len(trials) == 36, 'pair denominator')
        counts = {k: sum(r[k] for r in trials) for k in ('available','initial','final','changes_ok')}
        for key in ('initial','final'):
            counts[key+'_pairs'] = [[f, s] for (f, s), p in pairs.items() if all(r[key] for r in p.values())]
            counts[key+'_by_family'] = [sum(k == f for k, s in counts[key+'_pairs']) for f in range(1, 7)]
        counts['equal'] = [[f, s] for (f, s), p in pairs.items()
                           if equal_intervals(p['a']['states'], p['b']['states'])]
        arms[a] = counts
    totals = {k: sum(v[k] for v in arms.values()) for k in ('available','initial','final')}
    require(totals == dict(available=128, initial=49, final=37), 'historical count discrepancy')
    return dict(freeze=FREEZE, result=RESULT, totals=totals, arms=arms, details=details)


if __name__ == '__main__':
    os.umask(0o077)
    doc = analyze(*verify())
    path = RUN/'origin11.json'
    if not path.exists():
        with path.open('xb') as stream:
            stream.write(encode(doc))
    require(source(path) == encode(doc), 'old audit mismatch')
    print(json.dumps(doc['arms'], ensure_ascii=False))
