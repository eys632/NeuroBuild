"""Offline audit of the original study-04 F2 submissions. No model, CAD or repairs.

Run as a standalone script with -B. Input is read-only. A fresh subdirectory
name can be supplied to reproduce the audit without replacing prior evidence.
"""
from collections import Counter
import csv
import math
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OLD = ROOT / 'runtime/foundations/04'
DEST = ROOT / 'runtime/foundations/05/baseline'
GATES = ('syntax', 'types', 'cad', 'initial', 'valid', 'success')
CLASSES = ('missing_output', 'output_wire', 'output_other', 'undefined',
           'protected', 'duplicate', 'wire_as_solid', 'solid_as_wire',
           'vector_as_number', 'solid_as_vector', 'number_as_vector',
           'bad_vector', 'nested_command', 'literal', 'other_type', 'forward')


def independent(rows, task, specs):
    """Check every role, not just the first rejection. Use declared types only.

    A downstream check can be independent of any value or shape being produced.
    A duplicate name cannot establish a second legal definition. Retain the first
    declaration for further checks and do not invent a type for unresolved names.
    """
    defects, forward, constants = [], [], []
    types = {name: ('n', 0) for name in task['inputs']}

    def add(category, line, node, role, expected, actual, ref=''):
        defects.append(dict(category=category, line=line, node=node, role=role,
                            expected=expected, actual=actual, reference=ref))

    # These groups follow the order of study 04's bind passes, not source order.
    for line, (name, (op, *_)) in enumerate(rows, 1):
        if name == 'u':
            add('protected', line, name, 'id', 'available', 'reserved')
        elif name in types:
            add('duplicate', line, name, 'id', 'new', 'already defined', name)
        else:
            types[name] = (specs[op][0], line)
    for name in task['outputs']:
        actual, line = types.get(name, ('missing', None))
        if actual != 's':
            category = {'missing':'missing_output', 'w':'output_wire'}.get(actual, 'output_other')
            add(category, line, name, 'output', 's', actual)

    def role_check(value, expected, role):
        if type(value) is list:
            if expected == 'v' and len(value) == 3:
                for i, item in enumerate(value):
                    role_check(item, 'n', f'{role}[{i}]')
            else:
                add('vector_as_number' if expected == 'n' else 'bad_vector',
                    line, name, role, expected, f'array[{len(value)}]')
            return
        ref = ''
        if isinstance(value, str):
            ref = value
            if ref == '@u':
                add('protected', line, name, role, expected, 'reserved', ref)
                return
            if not ref.startswith('@') or ref[1:] not in types:
                add('undefined', line, name, role, expected, 'unknown', ref)
                return
            actual, at = types[ref[1:]]
            if at >= line:
                forward.append(dict(category='forward', line=line, node=name, role=role,
                                    expected='previous', actual=f'line {at}', reference=ref))
        elif type(value) is dict and 'op' in value:
            add('nested_command', line, name, role, expected, 'nested '+str(value['op']))
            return
        elif type(value) in (int, float) and abs(value) <= 1e6 and math.isfinite(value):
            actual = 'n'
        else:
            add('literal', line, name, role, expected, type(value).__name__)
            return
        if actual != expected:
            category = {('w','s'):'wire_as_solid', ('s','w'):'solid_as_wire',
                        ('s','v'):'solid_as_vector', ('n','v'):'number_as_vector'}
            add(category.get((actual,expected), 'other_type'), line, name, role, expected, actual, ref)

    for line, (name, (op, *args)) in enumerate(rows, 1):
        result, roles, kinds = specs[op]
        for role, kind, value in zip(roles.split(), kinds, args, strict=True):
            role_check(value, kind, role)
        if result == 'b' and all(type(x) in (int,float) for x in args):
            a,b = args
            truth = {'>':a>b, '<':a<b, '>=':a>=b, '<=':a<=b}[op]
            constants.append(dict(node=name, line=line, op=op, left=a, right=b, truth=truth))
    return defects + forward, constants


def audit():
    # Standalone loading avoids the same-named modules in the new study.
    sys.path.insert(0, str(HERE.parent/'foundation04'))
    import evaluate as old
    from language import Problem, SPECS, bind, parse
    from tasks import TASKS
    from wire import read

    old.compare(OLD/'primary', OLD/'replay')
    source = old.requests(OLD/'batch')  # checks source, payload and response digests
    keep = {k:v for k,v in source.items() if v['kind']=='main' and v['fmt']=='F2'}
    assert len(keep)==36 and {(v['case'],v['seed']) for v in keep.values()} == {
        (task,seed) for task in TASKS for seed in (101,202,303)}
    files = ['primary/primary.json','replay/primary.json','batch/frozen.json','tables/decisions.csv']
    saved = {path: old.sha(OLD/path) for path in files}
    assert read(OLD/'primary/run.json')['batch'] == saved['batch/frozen.json']
    primary = read(OLD/'primary/primary.json')
    with (OLD/'tables/decisions.csv').open(encoding='utf-8-sig',newline='') as f:
        table = {row['key']:row for row in csv.DictReader(f) if row['key'] in keep}
    assert len(table)==len(keep)

    attempts, findings, guards = [], [], []
    snapshots = {}
    for key,d in keep.items():
        path = OLD/'primary/rows'/key
        result = read(path/'result.json')
        snapshots[key] = old.fingerprint(path,result)
        assert snapshots[key]==primary['rows'][key]
        assert result['stage']==table[key]['stage'] and result['reason']==table[key]['reason']
        assert all(table[key][g]==str(result[g]) for g in GATES)
        task = TASKS[d['case']]
        assert d['meta']['ok']
        rows, first_stage, first_error = None, None, None
        try:
            rows = parse('F2',d['content'])
            bind(rows,task['inputs'],task['outputs'])
        except Problem as exc:
            first_stage,first_error = exc.stage,str(exc)
        if first_stage:
            assert (result['stage'], result['reason']) == (first_stage,first_error)
            assert not result['types'] and not result['steps']
        else:
            assert result['types'] and result['syntax']
            assert read(path/'document.json')==dict(inputs=task['inputs'],outputs=task['outputs'],commands=rows)
        issues, literals = independent(rows,task,SPECS) if rows else ([],[])
        assert bool(issues) == (first_stage in ('types','order'))
        for i, defect in enumerate(issues):
            findings.append(dict(key=key, first=i==0, **defect))
        guards.extend(dict(key=key,**g) for g in literals)
        attempts.append(dict(key=key,case=d['case'],seed=d['seed'],content_sha=d['meta']['content_sha'],
                             stage=result['stage'],reason=result['reason'],
                             first_category=issues[0]['category'] if issues else '',
                             issues=len(issues),**{g:result[g] for g in GATES}))

    counts = old.counts(keep,snapshots)['main']['F2']
    assert counts == primary['counts']['main']['F2']
    assert saved == {path:old.sha(OLD/path) for path in files}
    failures = [a for a in attempts if a['stage']=='types']
    static = [f for f in findings if f['key'] in {a['key'] for a in failures}]
    first = Counter(a['first_category'] for a in failures)
    def distinct(items):
        return Counter(c for k,c in {(f['key'],f['category']) for f in items})
    all_rows = distinct(static)
    extra_rows = distinct([f for f in static if not f['first']])
    hits = Counter(f['category'] for f in static)
    categories = {c:dict(first=first[c], attempts=all_rows[c], nonfirst_attempts=extra_rows[c],
                         occurrences=hits[c]) for c in CLASSES}
    assert sum(first.values())==len(failures) and set(hits)<=set(CLASSES)
    summary = dict(original_hashes=saved, protocol='04 main F2 only', counts=counts,
                   solved=sorted({r['case'] for r in attempts if r['success']}),
                   categories=categories, type_rejections=len(failures),
                   unique_failed_texts=len({a['content_sha'] for a in failures}),
                   static_occurrences=len(static),
                   with_additional_defects=sum(a['issues']>1 for a in failures),
                   with_different_category=len({f['key'] for f in static if
                      f['category']!=next(a['first_category'] for a in failures if a['key']==f['key'])}),
                   constant_false_guards=[g['key'] for g in guards if not g['truth']])
    return summary, dict(attempts=attempts,findings=findings,constant_guards=guards)


def main():
    if not __debug__:
        raise RuntimeError('run without -O')
    folder = Path(sys.argv[1]).resolve() if len(sys.argv)==2 else DEST
    if not folder.is_relative_to(DEST) or len(sys.argv)>2:
        raise ValueError('use the baseline directory or a fresh subdirectory')
    summary, reports = audit()
    from wire import save
    folder.mkdir(parents=True,exist_ok=True)
    if any(folder.iterdir()):
        raise FileExistsError('use a fresh baseline subdirectory for each recheck')
    for name,records in reports.items():
        if records:
            with (folder/(name+'.csv')).open('x',encoding='utf-8-sig',newline='') as f:
                writer=csv.DictWriter(f,fieldnames=list(records[0]))
                writer.writeheader()
                writer.writerows(records)
    save(folder/'summary.json',summary)
    print(summary)


if __name__ == '__main__':
    main()
