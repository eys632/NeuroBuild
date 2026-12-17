"""Offline evaluation for a complete, independently collected Windows block.

The caller verifies the journal, response digests and release evidence first.
No saved Linux response, p01/r01 path or transport is read by this module.
"""
from math import isfinite
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import reconstruct as source
from reconstruct import (encode, sha, require, schedule, scene_data, controls13, grade13,
                         contact_r, dispatch, ORIGINAL, RECOVERY, HERE)

# Only the two-way contrast is inherited from study 11; use the original
# summary and quote logic and the recovery report's common-menu analysis.
_contrast = source._pure_functions(HERE.parent / 'foundation11/stats11.py', ('contrast',),
                                   require=require)
stats = source._pure_module(ORIGINAL / 'stats13.py', stage10=source._stage, stats11=_contrast)
comparison = source._pure_module(RECOVERY / 'comparison_r.py', stage10=source._stage,
                                 stats11=_contrast, stats13=stats)
_labels = source._pure_module(ORIGINAL / 'labels13.py', stage10=source._stage)


def mock_responses():
    """Positive controls only; never mix these with observed trial records."""
    answers = {}
    for slot in schedule():
        obj = controls13.normal(slot['family'], slot['intent'], slot['arm'])
        answers[slot['key']] = encode(dict(
            model=source.guard10.MODEL, done=True, done_reason='stop', mock=True,
            message=dict(role='assistant', content=encode(obj).decode())))
    return answers


def _records(plan, responses, latency_ms):
    keys = list(plan)[2:]
    require(list(responses) == keys, 'missing, reordered or unexpected trial')
    if latency_ms is not None:
        require(set(latency_ms) == set(keys), 'incomplete latency data')
    records, origins = {}, set()
    for key, raw in responses.items():
        require(type(raw) is bytes and 0 < len(raw) <= 2 << 20, 'missing or oversized envelope')
        result = dispatch._normalize(raw)
        require(result['stage'] in ('ok', 'truncated'), 'unconfirmed envelope')
        envelope = dispatch._loads(raw)
        require(not envelope.get('error') and type(envelope.get('mock', False)) is bool,
                'error or invalid source marker')
        origins.add(envelope.get('mock', False))
        elapsed = None if latency_ms is None else latency_ms[key]
        require(elapsed is None or (type(elapsed) in (float, int) and isfinite(elapsed)
                                     and elapsed >= 0), 'invalid elapsed time')
        records[key] = dict(**result, request_sha=sha(plan[key]), response_sha=sha(raw),
                            latency_ms=elapsed, state='confirmed')
    require(len(origins) == 1, 'mixed synthetic and other envelopes')
    return records, origins.pop()


def _expanded(rows, bundle):
    """Same submitted bytes under D. No p01 first-95 or r01 source labels."""
    expanded = []
    for row in rows:
        targets = bundle['truth'][str(row['family'])][row['intent']]
        original = {k: v for k, v in row['official'].items() if k != 'diagnosis'}
        other = grade13.grade(row['raw'], 'D', row['axis'], targets)
        if original['format_ok'] or row['arm'] == 'D':
            require(encode(other) == encode(original), 'valid or D result changed under D')
        outcome = None
        if original['reason'] in ('syntax: unknown base', 'syntax: unknown alignment'):
            outcome = ('recovered' if other['final'] else
                       'coordinates' if other['available'] else 'format_or_calculation')
        expanded.append(dict(**row, text=row['raw'], text_sha=row['before'],
                             original=original, expanded=other, outcome=outcome))
    # describe() independently reconstructs the contact from each measured
    # endpoint with exact rationals, checks both grades and recounts all pairs.
    report = comparison.describe(expanded, bundle)
    report['cohorts'] = {}
    for seeds in ((101,), (202,), (303,), (202, 303)):
        cohort = [r for r in expanded if r['seed'] in seeds]
        by_mode = {}
        for mode in comparison.MODES:
            _, pairs = comparison.tables(cohort, mode)
            by_mode[mode] = dict(n=len(pairs['A']), wins={a: sum(t.values()) for a, t in pairs.items()},
                                 comparisons=stats.compare(pairs))
        report['cohorts']['+'.join(map(str, seeds))] = by_mode
    for row, check in zip(rows, expanded, strict=True):
        row.update(expanded=check['expanded'], outcome=check['outcome'])
    return report


def evaluate(responses, *, latency_ms=None):
    """288 ordered, confirmed raw Ollama trial envelopes (exclude both setup calls)."""
    plan, bundle = source.packets(), scene_data()
    records, synthetic = _records(plan, responses, latency_ms)
    fingerprint = source.fingerprints(plan)
    result = stats.result(records, bundle, fingerprint)
    rows = result['rows']
    # Independent contact audit also for the reversible quoting diagnostic.
    checks = [dict(**row, original=row['official'], expanded=row['quoted']) for row in rows]
    audit = contact_r.check_geometry(bundle, checks)
    for mode, audit_key in (('official', 'original'), ('quoted', 'expanded')):
        totals = audit[audit_key]
        require(totals['states'] == 4896 and totals['common_pair_n'] == 36, 'audit coverage')
        for arm, counts in totals['arms'].items():
            require(counts['pairs'] == result['summary'][mode]['arms'][arm]['pairs'],
                    'independent pair count')
    common = _expanded(rows, bundle)
    require(common['audit']['original']['pairs'] == result['summary']['official']['pairs'],
            'independent matched contrast')
    # This exploratory Linux count assumes only allowed-vocabulary JSON or
    # simple menu violations. Do not drop malformed submissions to force a count.
    try:
        labels = _labels.labels(rows, bundle)
    except (ValueError, TypeError, RecursionError, OverflowError):
        labels = {'unavailable': 'vocabulary or format outside the original label diagnostic'}
    result.update(mock=synthetic, plan_sha256=result.pop('seal'), common_menu=common,
                  quoted_contact=audit['expanded'], labels=labels)
    return result


if __name__ == '__main__':
    evidence = evaluate(mock_responses())
    print('OFFLINE synthetic controls only', len(evidence['rows']), 'submissions',
          evidence['common_menu']['audit']['original']['states'], 'states',
          sha(encode(evidence)))
