"""Export verified offline evidence to private CSVs and one self-contained HTML file."""
from base64 import b64encode
from csv import DictWriter
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from run12b import HERE, RUN, deny_writes_elsewhere, read_archive, pin, pinned, source
from analysis12b import PHASES, digest, encode, require
from grade12 import ORDER


def csv_bytes(rows):
    buf = StringIO()
    writer = DictWriter(buf, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode('utf-8-sig')


def bundle():
    docs = {}
    for label in ('summary','judgments'):
        doc = pinned('first-'+label+'.json')
        require(encode(doc) == encode(pinned('replay-'+label+'.json')), 'replay mismatch')
        docs[label] = doc
    first = docs['judgments']
    records, truth, public, primary = read_archive()
    manifest = pinned('manifest.json')
    require(first['manifest'] == digest(encode(manifest)) and
            first['rules'] == digest(encode(pinned('rules.json'))) and
            first['primary'] == digest(encode(primary)), 'unbound results')
    items = {}
    for old, new in zip(primary['rows'], first['rows'], strict=True):
        key = old['key']
        text = records[key]['text']
        m = manifest[key]
        require(key == new['key'] and m['before'] == digest(text.encode()) and
                m['after'] == digest(m['body'].encode()), 'unbound export')
        choices = first['alternatives'].get(key, dict(source='', choices=[]))
        items[key] = dict(raw=text, patch=m, original=old, quoted=new, **choices)
    require(len(items) == 108, 'missing rows')
    return dict(items=items, pairs=first['pairs'], summary=docs['summary'], public=public, truth=truth,
                order=ORDER, pin=digest(encode(docs['summary'])))


def tables(data):
    requests, variants, states, summary, pairs = [], [], [], [], []
    for key, item in data['items'].items():
        row, patch = item['original'], item['patch']
        record = {k: row[k] for k in ('key','arm','family','intent','seed','axis','request_sha','response_sha')}
        record.update(raw_json_string=json.dumps(item['raw'], ensure_ascii=False),
                      quoted_json_string=json.dumps(patch['body'], ensure_ascii=False),
                      source=item['source'], **{k:v for k,v in patch.items() if k != 'body'})
        for name in ('original','quoted'):
            record.update({name+'_'+k:item[name][k] for k in ('format_ok','available17',*PHASES,'reason')})
        record['works17'] = ' '.join(v['kind']+'='+v['value'] for v in item['choices'] if v['all17'])
        requests.append(record)
        for choice in item['choices']:
            pc = choice.get('point_check', {})
            variants.append(dict(key=key, source=item['source'],
                                 **{k:choice[k] for k in ('kind','value','unchanged','available17',*PHASES)},
                                 agrees=pc.get('agrees'), discrepancies=json.dumps(pc.get('differences'))))
        target = data['truth'][str(row['family'])][row['intent']]
        for name, result in [('original',row),('quoted',item['quoted'])] + [
                (v['kind']+'='+v['value'], v) for v in item['choices']]:
            for k in data['order']:
                sample = result['states'][k]
                point = result.get('point_check',{}).get('states',{}).get(k,{})
                cell = dict(key=key, variant=name, state=k, inputs=json.dumps(target[k]['inputs']),
                            expected_lo=target[k]['lo'], expected_hi=target[k]['hi'],
                            **{v:sample[v] for v in ('base','align','offset','size','lo','hi','ok','reason')})
                for field in ('point','expected','error','size_error','ok'):
                    cell['check_'+field] = point.get(field)
                states.append(cell)
    for entry in data['pairs']:
        p = entry['original']
        record = dict(arm=p['arm'], family=p['family'], seed=p['seed'], keys=' '.join(p['keys']),
                      modified=' '.join(entry['modified']))
        for kind in ('original','quoted'):
            record.update({kind+'_'+k:entry[kind][k] for k in ('status',*PHASES)})
        pairs.append(record)
    for variant in ('official','quoted'):
        for arm, v in data['summary'][variant]['arms'].items():
            summary.append(dict(variant=variant, arm=arm,
                                **{k:v[k] for k in ('format_ok','available17',*PHASES,
                                                    'pairs_initial','pairs','pairs4','pairs17')},
                                **{'pair_'+k:n for k,n in v['pair_classes'].items()}))
    return dict(requests=requests, variants=variants, states=states, summary=summary, pairs=pairs)


def render(data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',',':')).replace('<','\\u003c')
    template = source(HERE/'viewer.html').decode()
    script = template.split('<script>')[1].split('</script>')[0]
    token = b64encode(sha256(script.encode()).digest()).decode()
    return template.replace('@@HASH@@',token).replace('@@DATA@@',raw).encode()


def main():
    os.umask(0o077)
    sys.addaudithook(deny_writes_elsewhere)
    data = bundle()
    for label, rows in tables(data).items():
        print(label,len(rows),pin(label+'.csv',csv_bytes(rows)))
    print('review',pin('review.html',render(data)))


if __name__ == '__main__':
    main()
