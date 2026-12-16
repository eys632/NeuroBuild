"""Build offline tables and a self-contained review from verified stored measurements."""
from base64 import b64encode
import csv
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from paths13 import HERE, RUN
from ledger13 import save
from plan13 import make_plan
from run13 import read_seal, FROZEN
from stage10 import require, sha, source, exclusive, encode
from partial13 import summary, MODES
from geometry13 import check_geometry
from proof13 import verified
from labels13 import labels



def verify(rows, bundle, totals):
    counts = check_geometry(bundle, rows)
    for mode in MODES:
        require(encode(summary(rows, mode)) == encode(totals[mode]), 'aggregate drift')
    for mode in MODES:
        for arm, tally in counts[mode]['arms'].items():
            require(all(totals[mode]['arms'][arm][k]==n for k,n in tally.items()), 'geometry count')
    for row in rows:
        raw = row['raw'].encode()
        body = row['body'].encode()
        marks = row['patch']
        require(sha(raw) == row['before'] and sha(body) == row['after'], 'response changed')
        if marks:
            l, r = marks
            require(0 <= l < r <= len(raw) and row['status'] == 'quoted'
                    and body == raw[:l]+b'"'+raw[l:r]+b'"'+raw[r:], 'quote drift')
        else:
            require(raw == body and row['official'] == row['quoted'], 'unmarked edit')
    return counts


def render(bundle, rows, totals):
    data = {k:bundle[k] for k in ('scenes','specs','truth')}
    data.update(rejected=labels(rows, bundle)['rejected'], rows=rows, order=list(data['truth']['1']['a']),
                matched={m:totals[m]['matched'] for m in MODES},
                scores={m:totals[m]['arms'] for m in MODES})
    template = source(HERE/'viewer13.html').decode()
    require(all(template.count(tag)==1 for tag in ('@@DATA@@','@@HASH@@','<script>')), 'template')
    script = template.split('<script>')[1].split('</script>')[0]
    digest = b64encode(sha256(script.encode()).digest()).decode()
    payload = encode(data).decode().replace('<', '\\u003c')
    return template.replace('@@HASH@@', digest).replace('@@DATA@@', payload).encode()


def csv_data(rows, count):
    require(len(rows) == count, 'CSV length')
    stream = StringIO(newline='')
    writer = csv.DictWriter(stream, list(rows[0]))
    writer.writeheader()
    for row in rows:
        require(row.keys() == rows[0].keys(), 'CSV columns')
        # Keep model data inert in spreadsheets. Original bytes remain in the journal.
        writer.writerow({k:("'" + v if isinstance(v, str) and v.lstrip().startswith(('=', '+', '-', '@'))
                            else v) for k,v in row.items()})
    return stream.getvalue().encode('utf-8-sig')


def tables(bundle, rows):
    requests, states, pairs = [], [], {}
    for n, r in enumerate(rows, 1):
        f, i, s, arm = str(r['family']), r['intent'], r['seed'], r['arm']
        expect = bundle['truth'][f][i]
        spec = bundle['specs'][f][i]
        group = dict(family=f, name=bundle['scenes'][f]['name'], axis=r['axis'], kind=r['kind'],
                     seed=s, arm=arm, edit=r['edit'])
        pair = pairs.setdefault((f,s,arm), dict(group))
        item = dict(seq=n, key=r['key'], **group, intent=i, request=bundle['scenes'][f][i],
                    **{'requested_'+k:v for k,v in spec.items()})
        for k in ('direction','floor','envelope','raw','body','status','patch','tokens_in','tokens_out',
                  'latency_ms','request_sha','response_sha','before','after'):
            item[k] = r[k]
        for m in MODES:
            g = r[m]
            pair[m+'_'+i] = g['final']
            for k in ('format_ok','available','initial','final','first','reason'):
                item[m+'_'+k] = g[k]
            for k, v in g['diagnosis'].items():
                item[m+'_'+k] = json.dumps(v, separators=(',',':')) if isinstance(v,(list,dict)) else v
        requests.append(item)
        for k, t in expect.items():
            cell = dict(key=r['key'], state=k, distinguish=k==r['edit'], **t['inputs'],
                        expected_lo=t['lo'], expected_hi=t['hi'])
            for m in MODES:
                actual = r[m]['states'][k]
                cell.update({m+'_'+field:v for field,v in actual.items()})
                for end in ('lo','hi'):
                    v = actual[end]
                    cell[m+'_error_'+end] = v-t[end] if v is not None else None
            states.append(cell)
    for row in pairs.values():
        for m in MODES:
            if m+'_b' not in row:
                row[m+'_b'] = None
                row[m+'_pair'] = None
            else:
                row[m+'_pair'] = row[m+'_a'] and row[m+'_b']
        row['complete'] = row['official_pair'] is not None
    return {'requests.csv':csv_data(requests,95), 'states.csv':csv_data(states,1615),
            'pairs.csv':csv_data(list(pairs.values()),48)}


def main():
    os.umask(0o077)
    with exclusive(RUN):
        seal, plan, bundle = read_seal()
        fresh, audit = make_plan()
        require(list(plan.items()) == list(fresh.items()) and encode(audit) == source(FROZEN/'audit.json'),
                'reconstructed request bytes or menu check')
        raw = source(RUN/'partial-primary.json')
        data = json.loads(raw)
        rows, totals = data['rows'], data['summary']
        require(raw == source(RUN/'partial-replay.json') and data['seal']==seal
                and data['summary_sha256']==sha(encode(totals)), 'replay')
        require(verified(seal, plan, rows)==source(RUN/'service-audit.json'), 'receipt or monitoring')
        print(json.dumps(verify(rows, bundle, totals), ensure_ascii=False))
        extra = labels(rows, bundle)
        print(json.dumps(dict(arms=extra['arms'], blocks=extra['blocks'])))
        files = tables(bundle, rows)
        files['labels.json'] = encode(extra)
        files['review.html'] = render(bundle, rows, totals)
        for name, blob in files.items():
            path = RUN/name
            if not path.exists():
                save(path, blob)
            require(source(path) == blob, 'existing output differs')
            print(sha(blob), name)


if __name__ == '__main__':
    main()
