"""Build the offline review from scored rows, without executing any design."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def read(path):
    return json.loads(path.read_bytes())


def within(root, component):
    path = (root/component).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f'Unexpected evidence path in {root}')
    return path


class Evidence:
    def __init__(self):
        self.meshes = {}
        self.results = {}
        self.sources = {}

    def source(self, key, path):
        content = path.read_bytes()
        self.sources[key] = sha256(content).hexdigest()
        return json.loads(content)

    def step(self, path, state):
        row = dict(ok=state['ok'], status=state['status'], reason=state.get('reason'),
                   params=state.get('p'), preserved=state.get('preserved'), mesh=None, metrics=[])
        if 'observer' not in state or state['status'] in ('observer', 'infrastructure'):
            return row
        wd = within(path/'work', state['observer'])
        obs = read(wd/'observation.json')
        if obs['pass'] != state['ok'] or any(
                state['files'][k+'.brep'] != info['sha256'] for k, info in obs['objects'].items()):
            raise ValueError(f'Observation identity mismatch at {wd}')
        row['metrics'] = obs['metrics']
        mesh = obs.get('mesh')
        if mesh and mesh.get('v') and mesh.get('f'):
            # Share identical review triangles only. Measurements and judgments stay separate.
            tag = sha256(encode(mesh)).hexdigest()
            self.meshes.setdefault(tag, mesh)
            row['mesh'] = tag
        return row

    def result(self, base, relative, source):
        if relative is None:
            return None
        key = source+'/'+relative
        if key not in self.results:
            path = within(base, relative)
            r = read(path/'result.json')
            states = {name: self.step(path, s) for name, s in r.get('steps', {}).items()}
            bad = [{k: item.get(k) for k in ('near', 'edit', 'verdict', 'correct', 'flips', 'preserved')}
                   for item in r.get('invalid', [])]
            self.results[key] = dict(steps=states, first=r.get('first'), invalid=bad)
        return key

    def main(self, primary):
        source = self.source('primary', primary/'summary.json')['rows']
        rows = {}
        for key, item in source.items():
            # Include only public answers. Do not embed model response envelopes.
            fields = ('model', 'seed', 'case', 'pair', 'arm', 'scope', 'request', 'dimensions',
                      'inputs', 'outputs', 'relation', 'geometry', 'stage', 'reason', 'success',
                      'initial', 'valid', 'cad', 'r_ok', 'g_ok', 'series', 'cost')
            row = {k: item[k] for k in fields}
            for k in ('environment', 'r_error', 'g_error', 'sources'):
                row[k] = item.get(k)
            probe = item.get('probe')
            if probe:
                row['probe'] = dict(ok=probe['ok'], items=[
                    {k: v.get(k) for k in ('target', 'actual', 'ok', 'status', 'delta')}
                    for v in probe['items']])
            row['result'] = self.result(primary, item['path'], 'primary')
            rows[key] = row
        return rows

    def prefix(self, base, previous):
        # No use of the prior model client or CAD runner. Only the task labels and edit plan.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'foundation05'))
        try:
            from designs import TASKS
            import checks
        finally:
            sys.path.pop(0)
        source = self.source('prefix', base/'summary.json')['rows']
        rows = {}
        for key, item in source.items():
            case = item['case']
            task = TASKS[case]
            record = read(within(previous/'batch'/'calls', key)/'record.json')
            if len(record['commands']) != item['accepted']:
                raise ValueError(f'Adoption mismatch for {key}')
            labels = {}
            for name, parent, edits in checks.sequence(case, task['inputs']):
                labels[name] = dict(labels[parent] if parent else task['inputs'], **edits)
            row = {k: item[k] for k in ('case', 'seed', 'cohort', 'accepted', 'tail',
                                         'shared', 'outputs', 'invalid_required')}
            row.update(title=task['title'], request=task['request'], params=labels,
                       commands=record['commands'])
            for name in ('original', 'first', 'last'):
                slot = item[name]
                if name == 'original':
                    result = self.result(previous/'primary', 'rows/'+key, 'study05')
                else:
                    result = self.result(base, slot.get('path'), 'prefix')
                row[name] = {k: slot[k] for k in (
                    'stage', 'reason', 'finished', 'at', 'document_sha', 'cad', 'initial',
                    'valid', 'success', 'guards', 'invalid_ok', 'reopened') if k in slot}
                row[name]['result'] = result
            rows[key] = row
        return rows


def build(root, out):
    evidence = Evidence()
    rows = evidence.main(root/'primary')
    prefix = evidence.prefix(root/'prefix'/'primary', root.parent/'05')
    data = dict(rows=rows, prefix=prefix, meshes=evidence.meshes, results=evidence.results,
                sources=evidence.sources)
    out.mkdir(exist_ok=True, parents=True)
    payload = encode(data)
    with (out/'view.json').open('xb') as fp:
        fp.write(payload)
    print(len(rows), 'runs,', len(prefix), 'prior attempts,', len(evidence.meshes), 'unique meshes')
    print(out/'view.json', len(payload), 'bytes', sha256(payload).hexdigest())


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('root', type=Path, help='runtime/foundations/06')
    cli.add_argument('--out', type=Path, help='new review directory (defaults to root)')
    args = cli.parse_args()
    build(args.root.resolve(), (args.out or args.root).resolve())
