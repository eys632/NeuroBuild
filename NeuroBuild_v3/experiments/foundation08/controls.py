"""Predeclared hand controls on earlier public cases. No model and no new pairs."""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from pathlib import Path
import json
import sys
import traceback

from base8 import (LAB, calculate, compose, engine, geometry, lang,
                   oracle7, pairs7, relation, run_doc, save, sha)
from equations import check_r1, compile_r1
from shapes import compile_g


def fixtures():
    # The same solid cuts and comparisons as the original F2 controls.
    for case, equations, guards, solids in [
        ('mid', ['d+e=L', 'e-d=3000'],
         [['left', ['>', 'd-w/2', 0]], ['inside', ['>', 'e-500', 'd+w/2']],
          ['right', ['<', 'e+500', '@L']]],
         [['p', ['rect', [0, 0, 0], '@L', 200]], ['base', ['extrude', '@p', [0, 0, 3000]]],
          ['q', ['rect', ['d-w/2', -20, -20], '@w', 240]],
          ['a', ['extrude', '@q', [0, 0, 2120]]],
          ['r', ['rect', ['e-500', -20, -20], 1000, 240]],
          ['b', ['extrude', '@r', [0, 0, 2120]]],
          ['first', ['cut', '@base', '@a']], ['o', ['cut', '@first', '@b']]]),
        ('quarter', ['d=L-3*d'], [['test', ['>', '@L', '5*r']]],
         [['a', ['rect', [0, 0, 0], '@L', 600]], ['b', ['extrude', '@a', [0, 0, 80]]],
          ['c', ['circle', ['@d', 300, -10], [0, 0, 1], '@r']],
          ['tool', ['extrude', '@c', [0, 0, 100]]], ['o', ['cut', '@b', '@tool']]])]:
        group = pairs7.FAMILY[case]
        g0 = oracle7.ref_g(group)
        g1 = lang.emit('F2', guards + solids)
        named = json.loads(g1)
        inside = {}
        for node in named[len(guards):]:
            name = node.pop('id')
            for key in ('profile', 'base', 'tool'):
                if key in node:
                    node[key] = inside[node[key]]
            inside['@' + name] = node
        g2 = json.dumps(named[:len(guards)] + [dict(id='o', **inside['@o'])])
        r0 = oracle7.ref_r(case)
        r1 = json.dumps(equations)
        for r, expr in [('R0', r0), ('R1', r1)]:
            for g, text in [('G0', g0), ('G1', g1), ('G2', g2)]:
                yield case+'-'+r+g, case, r, expr, g, text, 'pass'
        mirror = json.dumps(['='.join(eq.split('=')[::-1]) for eq in equations])
        yield case+'-mirror', case, 'R1', mirror, 'G2', g2, 'pass'
        yield case+'-rename', case, 'R1', r1, 'G2', g2, 'pass'
        if case == 'quarter':
            equality = json.loads(g2)
            equality[0]['op'] = '>='
            yield 'equal-invalid', case, 'R1', r1, 'G2', json.dumps(equality), 'invalid'
            thin = json.loads(g2)
            thin[-1]['tool']['vector'][2] = 89.98  # from -10 to +79.98 in an 80 mm plate
            yield 'skin', case, 'R1', r1, 'G2', json.dumps(thin), 'initial'

    for case in ('ratio', 'radial'):
        g0 = oracle7.ref_g(pairs7.FAMILY[case])
        r0 = oracle7.ref_r(case)
        yield case+'-R0G0', case, 'R0', r0, 'G0', g0, 'pass'
        if case == 'radial':
            strict = json.loads(g0)
            strict[0]['op'] = '>'
            yield 'equal-valid', case, 'R0', r0, 'G0', json.dumps(strict), 'guard'
        else:
            for name, vector in [('axis', [0, '@d', '@h']), ('sign', ['-d', 0, '@h'])]:
                bad = json.loads(g0)
                bad[-1]['vector'] = vector
                yield name, case, 'R0', r0, 'G1', json.dumps(bad), 'initial'
            yield 'fixed', case, 'R1', '["d=300"]', 'G0', g0, 'edit'


def rename(doc):
    rows = lang.parse('F2', doc)
    replacements = {name: 'alias'+str(i) for i, (name, _) in enumerate(rows)
                    if name.startswith(('tmpR', 'tmpG'))}

    def follow(x):
        if isinstance(x, list):
            return [follow(v) for v in x]
        if isinstance(x, str) and x.startswith('@') and x[1:] in replacements:
            return '@' + replacements[x[1:]]
        return x

    assert replacements
    return lang.emit('F2', [[replacements.get(k, k), follow(expr)] for k, expr in rows]), replacements


def prepare(name, case, r, expr, g, text, expected):
    t = pairs7.TASKS[case]
    dims = pairs7.DIMS[pairs7.FAMILY[case]]
    rt, gt = {}, {}
    if r == 'R0':
        tree = relation(expr, t, dims)
    else:
        tree, rt = compile_r1(expr, t, dims)
    states = {}
    for step, parent, edit in oracle7.sequence(case, t['inputs']):
        p = dict(t['inputs'] if parent is None else states[parent]['p'], **edit)
        values = calculate(tree, p)
        diagnostic = {}
        if r == 'R1':
            actual, diagnostic = check_r1(tree, rt, p)
            assert actual == values
        states[step] = dict(p=p, values=values, check=diagnostic)
    rows = compile_g(g, text, t, dims, gt)
    # Re-enter the original parser with the unfolded text and verify both extensions.
    unfolded = lang.emit('F2', rows)
    assert rows == geometry(unfolded, t, dims)
    assert all(rows == compile_g(mode, unfolded, t, dims) for mode in ('G0', 'G1', 'G2'))
    doc, aliases = compose(t, tree, rows)
    renamed = {}
    if name.endswith('-rename'):
        doc, renamed = rename(doc)
    assert lang.bind(lang.parse('F2', doc), t['inputs'], t['outputs'])
    return dict(name=name, case=case, r=r, expr=expr, g=g, text=text, expected=expected,
                rt=rt, gt=gt, tree=tree, aliases=aliases, renamed=renamed, states=states,
                unfolded=unfolded, doc=doc)


def evaluate(folder, e, item):
    path = folder/'docs'/item['name']
    proof, result = run_doc(e, path, item['case'], item['doc'], oracle7)
    assert result['stage'] == 'pass' or not result['success']
    return dict(case=item['case'], expected=item['expected'], proof=proof,
                **{k:result[k] for k in ('stage', 'first', 'initial', 'valid', 'success', 'reason')},
                steps={s:dict(status=v['status'], ok=v['ok'],
                              brep={k:h for k,h in v.get('files', {}).items() if k.endswith('.brep')})
                       for s,v in result['steps'].items()},
                invalid=[v['verdict'] for v in result['invalid']])


def main(label):
    assert __debug__ and label.isidentifier()
    folder = LAB/'manual'/label
    folder.mkdir(parents=True, exist_ok=False)
    save(folder/'code.json', {k:sha(Path(__file__).with_name(k)) for k in
                              ['controls.py', 'equations.py', 'shapes.py', 'base8.py']})
    fixtures_list = [prepare(*v) for v in fixtures()]
    save(folder/'inputs.json', fixtures_list)
    e = engine(folder, oracle7)
    data, errors, counts = {}, {}, Counter()
    with ThreadPoolExecutor(4) as pool:
        jobs = {v['name']:pool.submit(evaluate, folder, e, v) for v in fixtures_list}
        for key, job in jobs.items():
            try:
                row = data[key] = job.result()
                counts.update(row['proof']['counts'])
                print(key, row['stage'], row['reason'], flush=True)
            except Exception:
                errors[key] = traceback.format_exc()
                print(key, errors[key], flush=True)
    for key, row in data.items():
        baseline = data.get(row['case']+'-R0G0')
        row['same_shapes'] = bool(baseline and row['steps'] == baseline['steps'])
        row['matches'] = (row['stage'] == row['expected'] and
                          (row['expected'] != 'pass' or
                           (row['success'] and row['same_shapes'] and row['invalid'] == baseline['invalid'])))
    summary = dict(inputs=sha(folder/'inputs.json'), rows=data, errors=errors,
                   matches=sum(v['matches'] for v in data.values()), counts=dict(counts))
    save(folder/'summary.json', summary)
    print(summary['matches'], len(fixtures_list), counts, sha(folder/'summary.json'))
    assert not errors and summary['matches'] == len(fixtures_list)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'primary')
