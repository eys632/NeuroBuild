"""Process only preserved responses. The two grade modes never change the model input."""
import argparse
import csv
import io
import os
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from paths_r import RUN
from origin_r import verified_original, SEAL, GRADE
from comparison_r import rescore, describe, MODES
from ledger_r import directory, save
from stage10 import encode, exclusive, require, sha, source


def process(join):
    plan, bundle, records, old = verified_original()
    origin = dict(p01_seal=SEAL, p01_grade=GRADE)
    if join:
        from run_r import completed
        from stats13 import result
        seal, recovered = completed()
        require(not records.keys() & recovered.keys(), 'duplicate source')
        records.update(recovered)
        require(list(records) == list(plan)[2:], 'joined order')
        ordinary = result(records,bundle,seal)
        require(encode(ordinary['rows'][:95])==encode(old),'joined baseline drift')
        origin.update(recovery_seal=seal, mixed_pair=[8,101], primary=ordinary['summary'])
    rows = rescore(bundle,records,old)
    if join:
        require(all(encode(r['original'])==encode({k:v for k,v in s['official'].items() if k!='diagnosis'})
                    for r,s in zip(rows,ordinary['rows'],strict=True)), 'inconsistent grade')
    stats = describe(rows,bundle)
    if join:
        stats['cohorts'] = {}
        for tag,seeds in [('101',[101]),('202',[202]),('303',[303]),('202+303',[202,303])]:
            from comparison_r import tables
            from stats13 import compare
            tab = {}
            for mode in MODES:
                _, pairs = tables([r for r in rows if r['seed'] in seeds],mode)
                tab[mode] = dict(n=len(pairs['A']), wins={a:sum(t.values()) for a,t in pairs.items()},
                                 comparisons=compare(pairs))
            stats['cohorts'][tag]=tab
    else:
        audit = stats['audit']['original']
        require(audit['common_n']==23 and audit['common_pair_n']==11
                and sum(bool(r['outcome']) for r in rows)==14, 'closed observation set')
    return dict(source=origin, rows=rows, summary=stats, summary_sha=sha(encode(stats))), bundle


def csv_bytes(rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, list(rows[0]))
    writer.writeheader()
    for row in rows:
        require(row.keys()==rows[0].keys(), 'CSV keys')
        writer.writerow(row)
    return stream.getvalue().encode('utf-8-sig')


def reports(data, bundle):
    summary, records = data['summary'], data['rows']
    requests, cells, comparisons = [], [], []
    for key,block in summary['blocks'].items():
        for a,check in block['comparisons'].items():
            comparisons.append(dict(block=key, arm=a, against='D', all_allowed=block['valid'], **check))
    for r in records:
        row = {k:r[k] for k in ('source','key','family','intent','seed','arm','text_sha',
                                 'request_sha','response_sha','outcome')}
        for m in MODES:
            grade = r[m]
            for k in ('format_ok','available','initial','final','first','reason'):
                row[m+'_'+k] = grade[k]
        requests.append(row)
        for name,goal in bundle['truth'][str(r['family'])][r['intent']].items():
            cell = dict(key=r['key'],state=name, **goal['inputs'], expected_lo=goal['lo'],expected_hi=goal['hi'])
            for mode in MODES:
                obs = r[mode]['states'][name]
                for k in ('lo','hi','base','align','offset','ok'):
                    cell[mode+'_'+k] = obs[k]
                for end in ('lo','hi'):
                    cell[mode+'_error_'+end] = None if obs[end] is None else obs[end]-goal[end]
            cells.append(cell)
    return {'requests.csv':csv_bytes(requests),'states.csv':csv_bytes(cells),
            'equivalence.csv':csv_bytes(comparisons),'pairs.csv':csv_bytes(summary['cases']),
            'summary.json':encode(summary)}


def publish(folder, name, blob):
    path = folder/name
    if not path.exists():
        save(path, blob)
    require(source(path)==blob, 'changed evidence '+name)


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser()
    ap.add_argument('action',choices=['grade','replay'])
    ap.add_argument('--joined',action='store_true', help='only after successful recovery and verified release')
    args = ap.parse_args()
    with exclusive(directory(RUN)):
        data,bundle = process(args.joined)
        blob = encode(data)
        folder = RUN/('joined' if args.joined else 'offline')
        if args.action=='grade':
            directory(folder,create=not folder.exists())
            publish(folder,'primary.json',blob)
        else:
            directory(folder)
            require(source(folder/'primary.json')==blob, 'independent re-read mismatch')
            publish(folder,'replay.json',blob)
            for name,raw in reports(data,bundle).items():
                publish(folder,name,raw)
        print(args.action, 'joined' if args.joined else 'p01', len(data['rows']), sha(blob))
        print('summary', data['summary_sha'])
        print('outcomes', data['summary']['violations'])


if __name__=='__main__':
    main()
