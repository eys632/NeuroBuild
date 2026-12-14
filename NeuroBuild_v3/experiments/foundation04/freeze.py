"""Seal a new research-04 batch. Queries local model metadata only, never /chat."""
from collections import Counter, defaultdict
from itertools import permutations
import json
from pathlib import Path
import re
import sys

import criteria
from guides import GUIDES
from language import FORMATS, bind, emit, inspect_values, parse
from reading import READ
import reference
import spec
from tasks import TASKS
import wire


HERE = Path(__file__).resolve().parent
SEEDS = (101, 202, 303)
PERMUTATIONS = tuple(permutations(FORMATS))
FRAME_RESERVE = 1024


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def schedule():
    """Cycle the starting permutation by case; rotate once per consecutive seed."""
    plan = {}
    for kind, cases, seeds, repeats in [('main', TASKS, SEEDS, 6),
                                       ('read', READ, SEEDS, 3),
                                       ('copy', GUIDES, SEEDS[:1], 1)]:
        orders, places = Counter(), defaultdict(set)
        for shift, seed in enumerate(seeds):
            for i, case in enumerate(cases):
                first = PERMUTATIONS[i % 6]
                order = first[shift:] + first[:shift]
                orders[order] += 1
                for pos, fmt in enumerate(order):
                    places[case, fmt].add(pos)
                    key = f'{kind}-{case}-{seed}-{fmt}'
                    plan[key] = dict(kind=kind, case=case, seed=seed, fmt=fmt)
        check(orders == Counter({p: repeats for p in PERMUTATIONS}), 'order bias '+kind)
        check(all(len(s) == len(seeds) for s in places.values()), 'position bias '+kind)
    check(len(plan) == 180, 'schedule length')
    return plan


def request(kind, case, seed, fmt):
    # No answers, expected measurements or auxiliary keys cross the public interface.
    if kind == 'read':
        task = {k: READ[case][k] for k in ('inputs', 'commands', 'question')}
        messages = spec.reading_prompt(fmt, task)
    else:
        task = {k: TASKS[case][k] for k in ('inputs', 'outputs', 'request')}
        messages = spec.prompt(fmt, task, GUIDES[case] if kind == 'copy' else None)
    return wire.payload(messages, seed)


def hidden_literals():
    """Include intermediate narrow-state edits, near boundaries and invalid values."""
    hidden = defaultdict(list)
    for case, task in TASKS.items():
        initial = task['inputs']
        for stage, _, edit in criteria.sequence(case, initial):
            for name, value in edit.items():
                if value != initial[name]:
                    hidden[value].append([case, stage, name])
        for stage, _, name, _, invalid in criteria.boundaries(case):
            for value in invalid:
                hidden[value].append([case, stage+'-invalid', name])
    return dict(hidden)


def compact(text):
    return ''.join(text.split())


def exposure(bodies, plan):
    """Inspect the actual message strings. No answers or hidden values are inserted."""
    hidden = hidden_literals()
    references = {key: reference.rows(key) for key in TASKS}
    forbidden = [compact(emit(fmt, rows)) for rows in references.values() for fmt in FORMATS]
    sample = {}
    for key, task in READ.items():
        rows = task['commands']
        for fmt in FORMATS:
            restored = parse(fmt, emit(fmt, rows))
            check(restored == rows, 'reading mismatch '+key+fmt)
            bind(restored, task['inputs'], ('o', 'j'))
            inspect_values(restored, task['inputs'])
        sample[key] = wire.digest(wire.encode(rows))
    report = dict(hidden_sources=hidden, reading_canonical_sha256=sample,
                  reference_documents=len(forbidden), requests={}, coincident=[])
    for key, body in bodies.items():
        info = plan[key]
        kind, case, fmt = info['kind'], info['case'], info['fmt']
        messages = body['messages']
        check([m['role'] for m in messages] == ['system', 'user'], 'chat roles '+key)
        check(all(set(m) == {'role','content'} for m in messages), 'message fields '+key)
        check(body == wire.payload(messages, info['seed']), 'payload options '+key)
        text = '\n'.join(m['content'] for m in messages)
        norm = compact(text)
        check(not any(answer in norm for answer in forbidden), 'reference commands '+key)
        guides = [k for k, v in GUIDES.items() if compact(v) in norm]
        check(guides == ([case] if kind == 'copy' else []), 'guide mismatch '+key)
        check(not re.search(r'"(?:invariant|objects|value|answer)"\s*:', text), 'reading key '+key)
        if kind == 'read':
            task = READ[case]
            # Verify a round trip for the exact document that the model will receive.
            head = '입력 '+json.dumps(task['inputs'])+'\n'
            tail = '\n'+task['question']
            user = messages[1]['content']
            check(user.startswith(head) and user.endswith(tail), 'reading fields '+key)
            check(parse(fmt, user[len(head):-len(tail)]) == task['commands'], 'reading rows '+key)
        else:
            task = TASKS[case]
            expected = (task['request']+'\n이미 정의한 입력 '+wire.encode(task['inputs']).decode()
                        +'\n최종 입체 이름 '+', '.join(task['outputs']))
            if kind == 'copy':
                expected += '\n아래 작성자가 정한 연산 순서를 해당 형식으로 옮겨라.\n'+GUIDES[case]
            check(messages[1]['content'] == expected, 'unexpected public content '+key)

        # Compare all scoring literals, including those of other designs, as whole numbers.
        # Signs do not exempt matches. Only the publicly requested inclusive minimum
        # for the tube also occurs as a boundary test value.
        for m in re.finditer(r'[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?', text):
            number = float(m[0])
            if kind == 'read':
                check(number != abs(READ[case]['answer']['value']), 'reading value '+key)
            if number in hidden:
                check(case == 'tube' and number == 70 and
                      text[m.start():].startswith(('70보다', '70은', '70 이상')),
                      'hidden literal '+key+' '+m[0])
                report['coincident'].append(dict(key=key, offset=m.start(), value=70,
                                                reason='explicit public inclusive minimum'))
        # Conservative planning estimate for byte-based tokenization, including the
        # entire transport envelope, a template allowance and maximum generation.
        size = len(wire.encode(body))
        budget = size + FRAME_RESERVE + body['options']['num_predict']
        check(budget <= body['options']['num_ctx'], 'context estimate '+key)
        report['requests'][key] = dict(payload_bytes=size, context_estimate=budget, guides=guides)
    report['largest'] = max(report['requests'], key=lambda k: report['requests'][k]['payload_bytes'])
    return report


def sources():
    paths = {p.name: p for p in HERE.iterdir() if p.suffix in ('.py', '.md')}
    for file in ('engine.py','author.py'):
        paths['../foundation03/'+file] = HERE.parent/'foundation03'/file
    return {k: wire.digest(p.read_bytes()) for k,p in sorted(paths.items())}


def freeze(folder):
    folder = Path(folder).resolve()
    check(folder.is_relative_to(wire.LAB) and folder != wire.LAB, 'outside research lab')
    check(not folder.exists() or not any(folder.iterdir()), 'batch must be empty')
    files = sources()
    check({'process.py','observe.py','worker.py','criteria.py'} <= files.keys(), 'incomplete protocol')
    plan = schedule()
    bodies = {key: request(**item) for key,item in plan.items()}
    report = exposure(bodies, plan)
    identity = wire.identity()
    wire.save(folder/'schedule.json', plan)
    wire.save(folder/'exposure.json', report)
    requests = {}
    for key, body in bodies.items():
        path = folder/'requests'/(key+'.json')
        wire.save(path, body)
        saved = path.read_bytes()
        check(saved == wire.encode(body), 'payload serialization '+key)
        requests[key] = wire.digest(saved)
    check(files == sources(), 'source drift while preparing batch')
    wire.save(folder/'frozen.json', dict(identity=identity, model=wire.MODEL, digest=wire.DIGEST,
              options=wire.OPTIONS, timeout=wire.TIMEOUT, frame_reserve=FRAME_RESERVE,
              sources=files, schedule_sha256=wire.digest((folder/'schedule.json').read_bytes()),
              exposure_sha256=wire.digest((folder/'exposure.json').read_bytes()), requests=requests))
    print('sealed', len(requests), 'requests', wire.digest((folder/'frozen.json').read_bytes()))
    print('largest', report['largest'], report['requests'][report['largest']])
    print('public numeric coincidences', len(report['coincident']))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('usage: freeze.py <empty batch folder under runtime/foundations/04>')
    freeze(sys.argv[1])
