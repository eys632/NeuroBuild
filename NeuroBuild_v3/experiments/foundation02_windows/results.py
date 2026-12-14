"""Verify immutable artifacts, collect CSV locally, print a deterministic Markdown snapshot."""
from pathlib import Path
import json,csv,hashlib,statistics
from collections import Counter

here=Path(__file__).resolve().parent
lab=here.parents[1]/'runtime/foundations/02'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def get(p):
    return json.loads(p.read_bytes())


def freeze():
    directory=lab/'summary'
    directory.mkdir(exist_ok=True)
    scores={}
    print('# 기초 연구 2 · 독립 관찰 동결본\n')
    print('2026-12-14 KST. 외부 사전 실험 열람 전. 최초 규약 8414dda, 구현 0b550a6, 전이 3d31529, 별도 보완 기준 bc6a791. 기본·전이는 한 형상에 최초와 한 변수 변경을 각각 실행했다. 표의 순서는 A 상자, B 단면, C 확장 단면, D 직접 메시다. 합격은 표본 검사 통과를 뜻한다.\n')
    print('## 자료 식별자\n')
    print('로컬 기준 경로는 `runtime/foundations/02/`다. 기본·전이·제거·반례·보완 행은 manifest.json, 재검산은 rechecked.json, 원본 편집은 hashes.json의 SHA-256이다.\n')
    for mode in ['negative','main','ablate','transfer','extra']:
        d,=lab.glob(mode+'-20*')
        for filename,h in get(d/'manifest.json').items():
            assert sha(d/filename)==h,filename
        for key,row in get(d/'all.json').items():
            assert row==get(d/key/'score.json')
            scores[mode+'/'+key]=row
        print('- `'+d.name+'`  `'+sha(d/'manifest.json')+'`')
    refile,=lab.glob('recheck-*/rechecked.json')
    newer=get(refile)
    for p in [refile,*sorted(lab.glob('native/*/hashes.json'))]:
        print('- `'+p.parent.name+'`  `'+sha(p)+'`')
    changed=[]
    for k,r in scores.items():
        if r['saved']:
            assert newer[k]['hash']==r['sha256'] and newer[k]['old']==r['passed']
            if r['passed']!=newer[k]['new']['passed']:
                changed.append(k)
    print('\n## 고정 판정과 검산\n')
    def pair(key,arm):
        return ' / '.join('통과' if scores[f'{key}-{arm}-{v}']['passed'] else '미달' for v in ['base','edit'])
    print('각 칸은 최초 / 변경 순이다. 편집 이력을 사용한 별도 FCStd 시험은 제외한다.\n')
    print('|세트|형상|A|B|C|D|\n|---|---|---|---|---|---|')
    for mode,file in [('main','base'),('transfer','transfer'),('extra',None)]:
        cases=get(here/(file+'.json')) if file else [('trapezoid','정사각형→사다리꼴')]
        for name,title,*_ in cases:
            group='배치 대조' if name=='turn90' else {'main':'기본','transfer':'신규','extra':'보완'}[mode]
            print('|'+group+'|'+title+'|'+'|'.join(pair(mode+'/'+name,a) for a in 'ABCD')+'|')
    print('\n## 연산 하나를 제외하거나 해상도를 낮춘 대조\n')
    print('|군·제거 조건|통과 / 배정|미통과|\n|---|---|---|')
    for variant in dict.fromkeys(t['config']['variant'] for k,t in scores.items() if k.startswith('ablate/')):
        runs=[t for k,t in scores.items() if k.startswith('ablate/') and t['config']['variant']==variant]
        failed=[t['config']['id'] for t in runs if not t['passed']]
        print(f"|{runs[0]['config']['arm']} {variant}|{len(runs)-len(failed)} / {len(runs)}|{', '.join(failed) or '없음'}|")
    print('\n정점 또는 연결을 비운 34회는 파일 작성 계약 거부다. boolean과 union·cut의 대체안은 중복된다.\n')
    print('## 부정 및 사후 보완 대조\n')
    for key,row in scores.items():
        if key.split('/')[0] in ('negative','extra'):
            print('- `'+key+'`  '+row['reason'])
    print(f'\n총 {len(scores)}행 중 파일을 저장한 {len(newer)}개를 다시 측정했다. 판정 변화 {len(changed)}건은 '+', '.join(changed)+'이다. 최초 표를 유지한다.\n')
    print('## 기본 최초 17개 중앙값\n')
    print('|측정값|A|B|C|D|\n|---|---:|---:|---:|---:|')
    fields='parameters input_bytes command_bytes code_lines code_bytes expanded_bytes file_bytes nvert ntri init_ms gen_ms save_ms verify_ms initial_mib peak_gen_mib peak_all_mib bounds_mm volume_pct area_pct hd_mm surface_mm'.split()
    for metric in fields:
        med=[statistics.median(r[metric] for k,r in scores.items() if k.startswith('main/') and k.endswith(arm+'-base')) for arm in 'ABCD']
        print('|'+metric+'|'+'|'.join(str(round(x,5)) for x in med)+'|')
    csvfile=directory/'measurements.csv'
    with csvfile.open('w',encoding='utf-8-sig',newline='') as fp:
        w=csv.writer(fp)
        w.writerow(['run','saved','valid','original','second','reason','ops','parts','rays','blocked','volume_mm3','target_mm3','sha256',*fields])
        for key,row in scores.items():
            w.writerow([key,row['saved'],row['valid'],row['passed'],newer[key]['new']['passed'] if key in newer else '',
                        row['reason'],json.dumps(row.get('ops')),row.get('parts'),row.get('rays'),row.get('blocked'),
                        row.get('volume'),row.get('volume_ref'),row.get('sha256'),*[row.get(k) for k in fields]])
    print('\n## 검토 자료\n')
    for p in (csvfile,lab/'review/index.html',lab/'view.json'):
        print('- `'+p.relative_to(lab).as_posix()+'`  `'+sha(p)+'`')


if __name__=='__main__':
    freeze()
