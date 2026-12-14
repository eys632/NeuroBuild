"""Assemble the read-only review from frozen calls and independent observations."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

import core  # Pins the study 4 parser, task definitions and wire format.
from designs import TASKS, NEW
import checks
import diagnostics


LABELS = dict(
    accepted='명령 채택', submitted='문서 제출', early='출력 미정의 상태에서 조기 종료',
    transport='호출 실패', truncated='생성 한도 잘림', budget='예산 소진',
    syntax='문법', types='참조·자료형', output='필수 출력', order='앞선 정의 위반',
    range='수치·자원 제한', guard='유효 입력 오거부', cad='입체 생성',
    observer='실측 실패', infrastructure='실행 환경', initial='최초 형상', edit='편집 형상',
    invalid='무효 편집', blocked='이전 저장본 없음', rejected='비교로 거부',
    wrong_guard='거부 근거 불충분',
)
LABELS['pass'] = '통과'


def labels(case, task):
    """Use the actual parameter names for X/Y and retain the order of edits."""
    x, y = task['inputs']
    names = dict(start='최초', x='첫 변경', xy=f'{x} → {y}', xy_y0=f'{y} 원복',
                 xy_back=f'{x} 원복 · 최초값', y='역순 첫 변경', yx=f'{y} → {x}',
                 yx_x0=f'{x} 원복', yx_back=f'{y} 원복 · 최초값',
                 extra_x='추가 조합', extra='추가 조합 후속', near='기본 경계 유효',
                 narrow='좁은 폭', wide='넓은 폭 경계', thin='좁은 폭 경계')
    if case == 'ring':
        names.update(small='첫 반경', other='둘째 반경', near='첫 반경 두께 경계', wide='둘째 반경 두께 경계')
    steps = []
    for name, _, edit in checks.sequence(case, task['inputs']):
        value = ', '.join(f'{k}={v}' for k, v in edit.items())
        steps.append(dict(id=name, label=(names[name]+'  '+value).rstrip()))
    return steps


def public_response(path, meta):
    """Only the public message may enter the HTML, never the response envelope."""
    if 'response' not in meta and not meta['ok']:
        return ''
    raw = path.read_bytes()
    if core.digest(raw) != meta['response']:
        raise ValueError(f'Changed response at {path}')
    try:
        text = json.loads(raw)['message']['content']
        if not isinstance(text, str):
            raise ValueError('Missing public text')
    except (ValueError, KeyError, TypeError):
        if not meta['ok']:
            return ''
        raise
    if meta['ok'] and core.digest(text.encode()) != meta['content_sha']:
        raise ValueError(f'Changed public message at {path}')
    return text


def history(folder, record):
    calls = []
    for row in record['history']:
        state = row['state'] or {}
        for i, m in enumerate(row['attempts'], 1):
            path = folder / f"{row['step']:02d}" / str(i)
            text = public_response(path/'response.json', m)
            event = row['outcome'] if i == len(row['attempts']) else 'transport'
            outcome = LABELS.get(event, event)
            if m.get('error'):
                outcome += ' · '+m['error']
            calls.append(dict(step=row['step'], attempt=i, seed=row['seed'], raw=text,
                              outcome=outcome, refs=state.get('refs'), missing=state.get('missing'),
                              tokens=[m.get('prompt_eval_count'), m.get('eval_count')],
                              seconds=m['seconds'], response=m.get('response')))
    return calls


def state(path, s):
    result = {'pass': s['ok'], 'metrics': [], 'mesh': None, 'p': s['p'],
              'reason': s['reason'], 'hashes': s.get('files')}
    if s['status'] == 'blocked':
        result['status'] = '미실행'
    elif s['status'] in ('ok', 'initial', 'edit'):
        obs = core.read(path/'work'/s['observer']/'observation.json')
        if obs['pass'] != s['ok'] or any(
                s['files'][k+'.brep'] != v['sha256'] for k, v in obs['objects'].items()):
            raise ValueError(f'Observation mismatch at {path}')
        result.update(metrics=obs['metrics'], mesh=obs['mesh'])
    elif 'files' in s or s['status'] in ('observer', 'infrastructure'):
        result['status'] = '미측정'
    else:
        result['status'] = '미생성'
    return result


def run(folder, path, case, steps, record):
    r = core.read(path/'result.json')
    calls = history(folder, record)
    costs = [sum(col) if None not in col else None for col in zip(*(c['tokens'] for c in calls))]
    step_names = {s['id']: s['label'] for s in steps}
    reason = r['reason']
    if r['first'] and r['stage'] != 'invalid':
        reason = step_names[r['first']]+' · '+reason
    invalid = '미실행' if any(checks.boundaries(case)) else '해당 없음'
    if r['invalid']:
        counts = Counter(x['verdict'] for x in r['invalid'])
        verdicts = dict(LABELS, accepted='잘못 수락', blocked='미실행')
        invalid = ' · '.join(f"{verdicts.get(k, k)} {n}건" for k, n in counts.items())
    return {
        'key': folder.name, 'pass': r['success'], 'stage': LABELS.get(r['stage'], r['stage']),
        'reason': reason, 'invalid': invalid, 'seconds': record['seconds'], 'tokens': costs or [None, None],
        'code': record['document'] if record['submitted'] else '', 'history': calls,
        'steps': {name: state(path, s) for name, s in r['steps'].items()},
    }


def reading_summary(rows):
    names = {1: '작성 예시 포함', 2: '읽기 지시', 3: '수치 대신 식', 4: '산술식만'}
    notes = dict(syntax='출력 계약 준수', relation='변경 입체와 불변 조건 모두 일치',
                 numeric='원문 수치 오차 0.05 mm 이내', transfer='숨은 두 치수 조합 모두 일치',
                 portable='원문과 두 치수 조합 모두 일치')
    summary = []
    for condition in sorted(rows):
        grades = rows[condition]
        if set(grades) != set(diagnostics.reading.READ):
            raise ValueError('Incomplete reading condition '+str(condition))
        for field, note in notes.items():
            if ((field == 'relation' and condition == 4) or
                    (field in ('transfer', 'portable') and condition != 3)):
                continue
            count = sum((g or {}).get(field) is True for g in grades.values())
            summary.append({'label': f'{condition} · {names[condition]}', 'note': note,
                            'pass': count, 'total': len(grades)})
    return summary


def build(batch, primary, out):
    frozen = (batch/'frozen.json').read_bytes()
    plan = json.loads(frozen)['plan']
    cases = {}
    reading = defaultdict(dict)
    for key, item in plan.items():
        folder = batch/'calls'/key
        record = core.read(folder/'record.json')
        case = item['case']
        if 'condition' in item:
            reading[item['condition']][case] = record['grade']
            continue
        seed, group = item['seed'], item['group']
        task = TASKS[case]
        request = core.read(folder/'00'/'1'/'request.json')['messages'][1]['content']
        common = core.spec.prompt(core.FMT, task)[1]['content']
        if not request.startswith(common) or (group == 'A' and request != common):
            raise ValueError('Request mismatch '+key)
        entry = cases.setdefault((case, seed), dict(
            id=case, title=task['title'], seed=seed, group='신규' if case in NEW else '기존',
            request=common, steps=labels(case, task), runs={}))
        if group in entry['runs']:
            raise ValueError('Duplicate run '+key)
        entry['runs'][group] = run(folder, primary/'rows'/key, case, entry['steps'], record)
    if not cases or any(set(c['runs']) != set('ABC') for c in cases.values()):
        raise ValueError('Missing design comparison')
    data = dict(cases=list(cases.values()), reading=reading_summary(reading), frozen_sha256=core.digest(frozen))
    core.save(out/'view.json', data)
    print(out/'view.json', len(cases), 'designs with seeds,', len(data['reading']), 'reading indicators')


if __name__ == '__main__':
    build(*(Path(s).resolve() for s in sys.argv[1:]))
