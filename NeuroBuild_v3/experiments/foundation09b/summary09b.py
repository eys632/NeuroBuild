"""Post-decision join. Upper bounds never count an already attempted failure as recoverable."""
from collections import Counter
import math
from statistics import fmean, median

from offline09b import LAB, csv_bytes, parse, read, read_table, require, sha, write

DECISIONS = ('retained', 'new', 'reject', 'hold')
COHORTS = ('new', 'old')
SEEDS = ('101', '202', '303')


def possibility(row, decision):
    require(decision in DECISIONS and row['BG'] in ('sent', 'skipped'), 'unknown opportunity')
    require((row['BG'] == 'sent') == (decision == 'retained'), 'ineligible submission')
    require(row['B'] == 'False' or row['BG'] == 'sent', 'skipped success')
    return row['B'] == 'True' or decision == 'new'


def bounds(rows, decisions):
    groups, pairlist, totals = [], [], []
    require(len(rows) == len(decisions) == 72, 'key count')
    sides = {}
    for r, decision in zip(rows, decisions, strict=True):
        require(r['BG_key'] == decision['key'] and int(r['BG_slot']) == decision['slot'], 'misjoin')
        key = r['cohort'], r['group'], r['seed'], r['side']
        require(key not in sides, 'duplicate')
        sides[key] = dict(A=r['A'] == 'True', B=r['B'] == 'True',
                          upper=possibility(r, decision['decision']), state=decision['decision'])
    for cohort in COHORTS:
        families = sorted({g for c, g, _, _ in sides if c == cohort})
        require(len(families) == 6, 'design count')
        for group in families:
            record = dict(cohort=cohort, group=group)
            members = []
            for seed in SEEDS:
                a, b = (sides[cohort, group, seed, label] for label in 'ab')
                pair = dict(cohort=cohort, group=group, seed=seed, a=a['state'], b=b['state'])
                for k in ('A', 'B', 'upper'):
                    pair[k+'a'], pair[k+'b'] = a[k], b[k]
                    pair[k+'_both'] = a[k] and b[k]
                members.extend((a, b))
                pairlist.append(pair)
            for tag in DECISIONS:
                record[tag] = sum(m['state'] == tag for m in members)
            for k in ('A', 'B', 'upper'):
                record[k+'_side'] = sum(m[k] for m in members)
                record[k+'_both'] = sum(p[k+'_both'] for p in pairlist[-3:])
                record[k+'_seeds'] = '|'.join(p['seed'] for p in pairlist[-3:] if p[k+'_both'])
            require(record['upper_side'] == record['B_side'] + record['new'], 'bound mismatch')
            groups.append(record)
        for label in (['all','outside_pad'] if cohort == 'new' else ['all']):
            items = [r for r in groups if r['cohort'] == cohort and (label == 'all' or r['group'] != 'pad')]
            total = dict(cohort=cohort, scope=label, sides=6*len(items), pairs=3*len(items), families=len(items))
            for tag in DECISIONS:
                total[tag] = sum(r[tag] for r in items)
            for k in ('A','B','upper'):
                total[k+'_side'] = sum(r[k+'_side'] for r in items)
                total[k+'_both'] = sum(r[k+'_both'] for r in items)
                total[k+'_any'] = sum(bool(r[k+'_both']) for r in items)
                total[k+'_every'] = sum(r[k+'_both'] == 3 for r in items)
            totals.append(total)
    return totals, groups, pairlist


def reasons(rows, decisions):
    output = []
    for cohort in (*COHORTS, 'all'):
        sample = [d for r, d in zip(rows, decisions, strict=True)
                  if r['BG'] == 'skipped' and (cohort == 'all' or r['cohort'] == cohort)]
        flags = Counter(f for d in sample for f in d['flags'])
        unique_flags = Counter('|'.join(d['flags']) for d in sample)
        repeated = sum(len(d['extras']) > 1 for d in sample)
        flags_union = sum(bool(set(d['flags']) & {'number','operator'}) for d in sample)
        output.append(dict(cohort=cohort, skipped=len(sample),
                           original_noun=flags['source_noun'], absent=flags['no_source_word'],
                           variable=flags['variable'], number=flags['number'], operator=flags['operator'],
                           number_or_operator=flags_union, multiple_reasons=sum(len(d['flags']) > 1 for d in sample),
                           multiple_occurrences=repeated, occurrences=sum(len(d['extras']) for d in sample),
                           other=sum(bool(set(d['flags']) - {'source_noun','no_source_word','number',
                                                             'operator','variable'}) for d in sample),
                           isolated_ok=sum(d['isolated_r0_stage'] == 'ok' for d in sample),
                           combinations=dict(sorted(unique_flags.items()))))
    return output


def describe(numbers):
    return dict(n=len(numbers), total=sum(numbers), mean=fmean(numbers), median=median(numbers),
                p95=sorted(numbers)[math.ceil(len(numbers)*.95)-1], peak=max(numbers))


def estimate(review, count):
    requests = read_table(read(review/'requests.csv'))
    submitted = [r for r in requests if r['calls']=='1']
    original = [r for r in submitted if r['role'] in ('BGa','BGb')]
    verdicts = [r for r in read_table(read(review/'verdicts.csv')) if r['arm']=='B'
                and r['G'] in {s['key'] for s in original}]
    replay = {r['key']: r for r in read_table(read(review/'replay.csv'))}
    durations = parse(read(review/'resources.json'))['phases']
    require(len(original)==len(verdicts)==45 and len(submitted)==369, 'BG cost sample')
    elapsed = {k: sum(x['seconds'] for x in v) for k,v in durations.items()}
    overhead = (elapsed['collect']-sum(float(r['seconds']) for r in submitted))/len(submitted)
    cad = [float(r['cad_seconds']) + float(r['diagnostic_seconds']) for r in verdicts]
    again = [float(replay[r['key']]['cad_s']) + float(replay[r['key']]['diagnostic_s']) for r in verdicts]
    dual = describe([x+y for x,y in zip(cad, again, strict=True)])
    bg = {k: describe([float(r[k]) for r in original]) for k in ('seconds','prompt','output')}
    scenarios = {}
    for stat, workers in (('mean',2), ('p95',1)):
        inference = count*(bg['seconds'][stat]+overhead)
        review_time = count*dual[stat]/workers
        pilot = elapsed['pilot'] if count else 0
        scenarios[stat] = dict(workers=workers, pilot=pilot, collection=inference, primary_and_replay=review_time,
                               total_minutes=(pilot+inference+review_time)/60)
    return dict(n=count, original_BG=bg, original_CAD=describe(cad), original_replay=describe(again),
                combined_CAD=dual, overhead_per_submission=overhead, scenarios=scenarios)


def run(source, output):
    require(source == LAB/'09' and output.is_relative_to(LAB/'09b') and output.resolve()==output, 'study paths')
    root = output.parent
    rows = read_table(read(root/'pairs/details.csv'))
    decisions = parse(read(root/'offline/decisions.json'))
    manifest = parse(read(root/'offline/budget.json'))
    totals, groups, pairs = bounds(rows, decisions)
    why = reasons(rows, decisions)
    require([d['key'] for d in decisions if d['decision']=='new'] == [t['key'] for t in manifest['targets']],
            'budget order')
    for t in manifest['targets']:
        require(t['file'] == f"{t['slot']:03}.request.json", 'unexpected file')
        raw = read(root/'offline/packets'/t['file'], t['sha256'])
        require(len(raw) == t['size'] and parse(raw)['options']['seed']==t['seed'], 'packet')
    n = sum(r['new'] for r in groups)
    require(n==manifest['bg_limit']==len(manifest['targets']), 'plan size')
    initial = parse(read(root/'initial/summary.json'))
    stages = parse(read(root/'boundaries/summary.json'))['aggregates']
    require(stages['new']['funnel']['save_to_initial']==initial['cases'], 'initial attrition')
    cases = read_table(read(root/'initial/cases.csv'))
    designs = read_table(read(root/'boundaries/designs.csv'))
    require({c['key'] for c in cases} == {d['key'] for d in designs if d['cohort']=='new' and
            d['first_saved']=='True' and d['initial']=='False'}, 'initial keys')
    for item in rows:
        for arm in 'AB':
            d, = (x for x in designs if x['key']==item[arm+'_key'])
            require(d['final']==item[arm], 'original score')
    output.mkdir(mode=0o700)
    for name, report in [('totals',totals), ('groups',groups), ('paired',pairs)]:
        write(output/(name+'.csv'), csv_bytes(report))
    write(output/'summary.json', dict(totals=totals, reasons=why, budget_sha=sha(read(root/'offline/budget.json')),
                                     estimate_seconds=estimate(source/'review',n)))
