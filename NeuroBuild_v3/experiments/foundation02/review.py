"""Build a portable offline review and CSV from saved surfaces, without CAD imports."""
import argparse
import base64
import csv
import json
from pathlib import Path
import numpy as np
from . import cases

HERE=Path(__file__).resolve().parent
SUMMARY=('key','edit','method','passed','ops','bytes','output_bytes','ms','volume_pct',
         'error_mm','p95_mm','wrong_sides','probes','blocked','paths','components','triangles')
TITLES={'volume':'체적 오차 초과','surface':'표본 거리 초과','components':'입체 수 불일치',
        'sides':'표면 안팎 불일치','passage':'관통 경로가 막힘'}


def packed(points,scale):
    # Zigzag-varint encoding, with a separate accumulator for each axis.
    data=np.rint(points*scale).astype(np.int64)
    data[1:]=data[1:]-data[:-1]
    data=(data<<1)^(data>>63)
    if data.max()>=2**31:
        raise ValueError('Viewer coordinate overflow')
    buf=bytearray()
    for x in data.ravel().tolist():
        while x>=128:
            buf.append(128 | (x&127))
            x>>=7
        buf.append(x)
    return base64.b64encode(buf).decode('ascii')


def entry(row,root):
    item={k:row.get(k) for k in ('method','volume_pct','error_mm','ops','bytes','ms','blocked','paths')}
    item.update({'pass':row['passed'],'reason':row.get('exception') or
                 ' · '.join(TITLES[k] for k,v in row['checks'].items() if not v)})
    file=root/row['tag']/'surface.npz'
    if file.is_file():
        with np.load(file,allow_pickle=False) as src:
            item.update(points=packed(src['v'],1000),cells=packed(src['f'],1))
    return item


def read(src):
    return json.loads((src/'run.json').read_bytes())['rows']


def create(main,assembly,out):
    out.mkdir(parents=True,exist_ok=True)
    tasks=read(main)+read(assembly)
    by_id={(r['key'],r['edit'],r['method']):r for r in tasks}
    if len(by_id)!=len(tasks) or len(tasks)!=96:
        raise ValueError('Incomplete run')
    held=json.loads((HERE/'held.json').read_bytes())
    items=[]
    ordered=[]
    for key in [*cases.CASES,'held']:
        name,desc=cases.LABELS[key] if key!='held' else (held['name'],held['description'])
        variants=[]
        for edit in (0,1):
            rows=[by_id[key,edit,m] for m in 'ABCD']
            ordered.extend(rows)
            if key=='held':
                params='별도 조합  ·  입구 반지름 '+str(rows[0]['parts'][0]['p']['R'])+' mm'
            else:
                d=cases.variant(key,edit)
                vals=[f"{k} {v}"+("°" if k=="alpha" else ("개" if k=="N" else " mm")) for k,v in d.items()]
                params='  ·  '.join(vals)
            variants.append(dict(label='치수 변경' if edit else '원형',params=params,
                                 rows=[entry(r,assembly if key=='held' else main) for r in rows]))
        items.append(dict(key=key,name=name,description=desc,variants=variants))
    with (out/'results.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,SUMMARY,extrasaction='ignore',lineterminator='\n')
        writer.writeheader()
        for row in ordered:
            writer.writerow({k:round(v,8) if isinstance(v,float) else v for k,v in row.items()})
    payload=json.dumps(dict(cases=items,tolerance=2),separators=(',',':'),ensure_ascii=False,
                       allow_nan=False).replace('<',r'\u003c')
    source=(HERE/'viewer.html').read_text(encoding='utf8')
    if source.count('__NB_DATA__')!=1:
        raise ValueError('Template missing')
    (out/'NeuroBuild_Study02.html').write_text(source.replace('__NB_DATA__',payload),encoding='utf8')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for name in ('main','assembly','out'):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    create(args.main,args.assembly,args.out)
