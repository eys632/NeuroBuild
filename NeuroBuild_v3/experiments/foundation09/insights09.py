"""Companion counts for the preregistered summaries. All classifications are descriptive."""
import csv
from collections import Counter, defaultdict

from compat09 import LAB
from linux09 import _read_json
from seal09 import FILE
from session09 import ensure
from tables09 import table
from telemetry09 import stats


def paths(dimensions):
    seen = [d for d in dimensions if d['use']!='unreached']
    attached = [d for d in seen if d['use']=='solid']
    used = Counter(d['use'] for d in dimensions)
    observed = Counter(d['effect'] for d in attached)
    by_design = defaultdict(list)
    for d in seen:
        by_design[d['key']].append(d)
    return dict(symbols=len(dimensions),readable=len(seen),solid=len(attached),
                comparison=used['comparison'],unused=used['unused'],unreached=used['unreached'],
                changed=observed['changed'],unchanged=observed['unchanged'],
                inconclusive=observed['uninterpretable'],unprobed=observed['unreached'],
                unused_changed=sum(d['use']=='unused' and d['effect']=='changed' for d in seen),
                designs=len(by_design),
                any_solid=sum(any(d['use']=='solid' for d in a) for a in by_design.values()),
                all_solid=sum(all(d['use']=='solid' for d in a) for a in by_design.values()),
                no_use=sum(all(d['use']=='unused' for d in a) for a in by_design.values()),
                any_effect=sum(any(d['effect']=='changed' for d in a) for a in by_design.values()))


def paired(rows):
    data = defaultdict(dict)
    for r in rows:
        data[r['cohort'],r['group'],r['seed']][r['arm']+r['side']] = r['success']
    for (pool,group,seed),scores in data.items():
        ensure(len(scores)==8,'missing response')
        pairs = {a:scores[a+'a'] and scores[a+'b'] for a in 'ABCD'}
        yield dict(cohort=pool,group=group,seed=seed,**scores,**pairs)


def funnel(rows):
    return dict(assigned=len(rows),compiled=sum(bool(r.get('proof')) for r in rows),
                first_saved=sum(bool(r['cad']) for r in rows),initial=sum(bool(r['initial']) for r in rows),
                valid=sum(bool(r['valid']) for r in rows),final=sum(r['success'] for r in rows))


def run():
    frozen = _read_json(FILE)
    root = LAB/'runs'/frozen['id']
    folder = LAB/'review'
    ensure(_read_json(root/'primary/summary.json')['stable']==_read_json(folder/'audit.json')['stable'],
           'verify both phases first')
    rows = _read_json(root/'primary/summary.json')['rows']
    usage = _read_json(root/'primary/usage.json')
    relations = _read_json(folder/'relations.json')
    def read_csv(name):
        f = folder/(name+'.csv')
        ensure(f.resolve(strict=True)==f,'linked table')
        with f.open('r',encoding='utf-8-sig',newline='') as inp:
            return list(csv.DictReader(inp))
    dimensions = read_csv('dimensions')
    decisions = {r['key']:r for r in read_csv('verdicts')}
    ensure(len(rows)==len(decisions)==288 and len(relations)==144,'coverage')
    for r in rows:
        d = decisions[r['key']]
        ensure(d['stage']==r['stage'] and str(r['success'])==d['success'],'verdict disjoint')
        for k in ('cad','initial','valid'):
            r[k] = d[k]=='True'
    scores = list(paired(rows))
    table(folder/'paired.csv',scores)
    diag,stage,cost,assist = [],[],[],[]
    for pool in ('new','old','all'):
        for arm in 'ABCD':
            selected = [r for r in rows if r['cohort']==pool or pool=='all']
            selected = [r for r in selected if r['arm']==arm]
            stage.append(dict(cohort=pool,arm=arm,**funnel(selected)))
            if arm in 'ABC':
                times = []
                for r in selected:
                    submitted = [usage['requests'][r[k]] for k in ('r_key','g_key') if r[k]]
                    durations = [v['seconds'] for v in submitted if v['calls']]
                    if durations and all(s is not None for s in durations):
                        times.append(sum(durations))
                cost.append(dict(cohort=pool,arm=arm,**stats(times)))
            if arm in 'BCD':
                for only in (False,True):
                    subset = [d for d in dimensions if d['arm']==arm and
                              (pool=='all' or d['cohort']==pool) and (not only or d['success']=='True')]
                    diag.append(dict(cohort=pool,arm=arm,success_only=only,**paths(subset)))
            if arm in 'CD':
                for match in ('matched','different','other'):
                    picked = []
                    for r in selected:
                        b = relations[r['key'][:-2]+'C'+r['side']]
                        ensure(r['r_key']==b['r_key'],'relation key')
                        flag = b['comparison'] if b['comparison'] in ('matched','different') else 'other'
                        if flag==match:
                            picked.append(r)
                    assist.append(dict(cohort=pool,arm=arm,relation=match,**funnel(picked)))
    for name,records in (('paths',diag),('funnel',stage),('submitted_latency',cost),('specified',assist)):
        table(folder/(name+'.csv'),records)
    table(folder/'relation_summary.csv',[
        dict(key=k,case=r['case'],arm=r['arm'],seed=r['seed'],side=r['side'],cohort=r['cohort'],
             definition_ok=r['definition_ok'],issues=r['definition_issues'],oov=r['oov'],
             r0_stage=r['r0_stage'],isolated_r0_stage=r['isolated_r0_stage'],comparison=r['comparison'],
             states_compared=r['compared'],mismatches=r['mismatches'],shared_with=r['shared_with'],
             success=decisions[k]['success'],stage=decisions[k]['stage']) for k,r in relations.items()])
    print(len(scores),'paired comparisons,',len(dimensions),'symbols')


if __name__=='__main__':
    run()
