"""Pure paired diagnostics. No file IO and no transport."""
from collections import Counter
from hashlib import sha256
import json

import paths12b
import alternatives
import quote12b
import stats12
from grade12 import ORDER, PRIMARY, MOVED
from schedule12 import schedule
from stage10 import encode, require

PHASES = ('initial', 'final', 'moved', 'all17')
GROUPS = dict(initial=('start',), final=PRIMARY, moved=MOVED, all17=ORDER)
ARMS = 'ABC'


def digest(raw):
    return sha256(raw).hexdigest()


def derive(records, public):
    """Only body, field schema and names cross the transformation boundary."""
    manifests = {}
    for slot in schedule():
        key = slot['key']
        record = records[key]
        require(record['stage'] == 'ok', 'incomplete response')
        text = record['text']
        names = (*public[str(slot['family']) + slot['intent']]['inputs'], 'S')
        item = quote12b.transform(text, slot['arm'], names)
        original, result = text.encode(), item['body'].encode()
        added = item['insertions']
        require(added == sorted(set(added)) and len(added) % 2 == 0 and
                all(type(i) is int and 0 <= i <= len(original) for i in added), 'invalid boundaries')
        require((item['status'] == 'quoted') == bool(added), 'unrecorded change')
        positions = [at+i for i, at in enumerate(added)]
        check = bytearray(result)
        for at in reversed(positions):
            require(check.pop(at) == 34, 'not a quote')
        require(check == original, 'not a reversible insertion')
        manifests[key] = dict(**item, inserted_at=positions, before=digest(original), after=digest(result))
    return manifests


def verify_rows(rows, truth):
    for slot, r in zip(schedule(), rows, strict=True):
        require(all(r[k] == v for k, v in slot.items()), 'schedule mismatch')
        target = truth[str(r['family'])][r['intent']]
        require(tuple(r['states']) == tuple(target) == ORDER, 'state mismatch')
        for name, v in r['states'].items():
            ok = all(v[k] is not None and abs(v[k]-target[name][k]) <= 1e-9 for k in ('lo','hi'))
            require(ok == v['ok'], 'endpoint mismatch')
        for metric, states in GROUPS.items():
            require(r[metric] == all(r['states'][s]['ok'] for s in states), 'verdict mismatch')


def baseline(records, truth, primary):
    rows = stats12.score(records, truth)
    verify_rows(rows, truth)
    reference = dict(seal=paths12b.SEAL, rows=rows, summary=stats12.summary(rows))
    require(encode(reference) == encode(primary) and digest(encode(reference)) == paths12b.RESULT,
            'frozen primary mismatch')
    for arm, expected in zip(ARMS, [(33,11,3), (35,8,2), (27,18,6)]):
        counts = reference['summary']['arms'][arm]
        require(tuple(counts[k] for k in ('format_ok','final','pairs')) == expected, 'arm mismatch')
    return rows


def summarize(rows):
    stats = stats12.summary(rows)
    pair_rows = []
    for arm in ARMS:
        group = [r for r in rows if r['arm'] == arm]
        by_id = {(r['family'], r['seed'], r['intent']): r for r in group}
        pairs = []
        for family, seed in sorted({(f, s) for f, s, _ in by_id}):
            children = [by_id[family, seed, i] for i in 'ab']
            flags = {k: all(r[k] for r in children)
                     for k in ('format_ok','available','available17',*PHASES)}
            status = ('pass' if flags['final'] else 'format' if not flags['format_ok'] else
                      'numeric' if not flags['available'] else 'position')
            pairs.append(dict(arm=arm, family=family, seed=seed, keys=[c['key'] for c in children],
                              status=status, **flags))
        tab = stats['arms'][arm]
        require(len(pairs) == 18, 'missing pairs')
        for k, suffix in zip(PHASES, ('_initial','','4','17')):
            require(sum(p[k] for p in pairs) == tab['pairs'+suffix], 'pair count')
        tab['pair_classes'] = {k: sum(p['status'] == k for p in pairs)
                               for k in ('pass','format','numeric','position')}
        pair_rows.extend(pairs)
    return stats, pair_rows


def diagnose(group):
    """Count a submission once per manipulation, even if multiple alternatives work."""
    verdicts = {}
    for phase in PHASES:
        membership = {}
        for key, choices in group.items():
            membership[key] = sorted({v['kind'] for v in choices if v[phase]})
        kinds = sorted({v['kind'] for choices in group.values() for v in choices})
        counts = {kind: sum(kind in wins for wins in membership.values()) for kind in kinds}
        verdicts[phase] = dict(by_kind=counts, membership=membership,
                               combinations=dict(Counter('+'.join(v) or 'none' for v in membership.values())),
                               overlap=sum(len(v) > 1 for v in membership.values()),
                               union=sum(bool(v) for v in membership.values()),
                               remaining=[k for k,v in membership.items() if not v])
    checks = [v for choices in group.values() for v in choices if v['kind'] == 'align']
    return dict(n=len(group), trials=sum(map(len, group.values())),
                zero_sign=sum(v['kind']=='sign' and v['unchanged'] for vs in group.values() for v in vs),
                incomplete=sum(not v['available17'] for vs in group.values() for v in vs),
                point_checks=len(checks),
                point_disagreement=[k for k, vs in group.items()
                                    if any(v['kind']=='align' and not v['point_check']['agrees'] for v in vs)],
                **verdicts)


def analyze(records, truth, before, manifest):
    """Only the sealed quotes are regraded. Oracle alternatives are a separate table."""
    require(list(manifest) == [r['key'] for r in before], 'manifest order')
    submitted = {k: dict(records[k], text=m['body']) for k, m in manifest.items()}
    after = stats12.score(submitted, truth)
    verify_rows(after, truth)
    candidates = {}
    groups = {source: {a: {} for a in ARMS} for source in ('original', 'new')}
    changes = {}
    for old, new in zip(before, after, strict=True):
        key = old['key']
        m = manifest[key]
        require(m['before'] == digest(records[key]['text'].encode()) and
                m['after'] == digest(submitted[key]['text'].encode()), 'changed body')
        changed = bool(m['insertions'])
        if old['format_ok'] or not changed:
            require(not changed and encode(new) == encode(old), 'unchanged submission drift')
        else:
            changes[key] = {k:new[k] for k in ('format_ok','available17',*PHASES)}
        if new['available17'] and not new['all17']:
            source = 'original' if old['available17'] else 'new'
            target = truth[str(new['family'])][new['intent']]
            choices = alternatives.enumerate_one(old if source=='original' else new, target)
            require(len(choices) == (6 if new['arm']=='C' else 3), 'incomplete alternatives')
            groups[source][new['arm']][key] = choices
            candidates[key] = dict(source=source, choices=choices)
    summary = dict(changes=changes)
    paired = {}
    for label, rows in [('official',before), ('quoted',after)]:
        summary[label], paired[label] = summarize(rows)
    matched = []
    for p, q in zip(paired['official'], paired['quoted'], strict=True):
        require(p['keys'] == q['keys'], 'mismatched pair')
        matched.append(dict(original=p, quoted=q, modified=[k for k in p['keys'] if k in changes]))
    summary['alternatives'] = {src:{arm:diagnose(group) for arm,group in arms.items()}
                               for src, arms in groups.items()}
    return dict(rows=after, pairs=matched, alternatives=candidates), summary
