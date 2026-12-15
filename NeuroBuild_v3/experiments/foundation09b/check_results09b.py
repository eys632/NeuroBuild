"""Recheck derived tables, measurements, meshes and the local view. No transport or CAD jobs."""
import csv
from pathlib import Path

from phase09b import ROOT, parse, read, require, sha
import compare09b
import evidence09b
import relations09b
import view09b


def audit_rows(cases, rows):
    steps = {}
    for case in cases:
        key = f"{case['group']}-{case['seed']}-B{case['side']}"
        model = case['arms']['B']['steps']
        baseline = case['arms']['ref']['steps']
        for s,b in zip(model,baseline,strict=True):
            require(s['id']==b['id'] and s['inputs']==b['inputs'], 'reference state')
            require((key,s['id']) not in steps, 'duplicate display state')
            steps[key,s['id']] = s
    n = 0
    for row in rows:
        s = steps.pop((row['key'],row['step']))
        for column,name in [('targets','expected'),('actual','actual'),('inputs','inputs'),('dimensions','dimensions')]:
            require(parse(row[column])==s[name], 'display/export mismatch '+column)
        require(int(row['measurements'])==len(s['metrics']) and row['status']==s['status']
                and row['passed']==str(s['success']) and row['reached']==str(s['reached'])
                and parse(row['differences'])==[m for m in s['metrics'] if not m['ok']], 'state measurement')
        n += 1
    require(not steps,'missing exported states')
    return n


def verify():
    compare09b.run(ROOT)
    scores = evidence09b.verify_records(ROOT)
    resources = evidence09b.resources(ROOT)
    relations09b.run(ROOT)
    view = view09b.build(ROOT)
    content = read(ROOT/'index.html')
    require(view09b.document(view)==content,'viewer drift')
    with (ROOT/'edits.csv').open(encoding='utf-8-sig',newline='') as stream:
        states = audit_rows(view['cases'],csv.DictReader(stream))
    return dict(verified=scores['n'], measurements=scores['equal'], states=states,
                display_meshes=len(view['meshes']), html_sha=sha(content),
                calls=resources['calls'], observations=resources['observations'], stable=scores['stable'])


if __name__=='__main__':
    print(verify())
