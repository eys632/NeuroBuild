"""Assemble measurements and real meshes only, without running a generator again."""
from pathlib import Path
import json
from itertools import groupby

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]/'runtime/foundations/02'


def read(file):
    return json.loads(file.read_bytes())


def steps(path,mesh):
    events=[]
    if (path/'commands.json').exists():
        seq=read(path/'commands.json')
        for op,chunk in groupby(seq,key=lambda x:x[0]):
            count=sum(c[1] for c in chunk)
            if count:
                events.append(dict(label=f'{op} × {count}',mesh=None))
        if len(events)>18:
            events=events[:9]+[dict(label=f'반복 기록 {len(events)-16}개 생략 · 입력 탭에서 전체 확인',mesh=None)]+events[-7:]
    elif mesh:
        events.append(dict(label='정점 좌표 작성 · '+str(len(mesh['v']))+'점',mesh=None))
        for q in (25,60):
            events.append(dict(label=f'직접 연결 순서 · 앞 {q}%의 면 (열린 상태)',
                         mesh=dict(v=mesh['v'],f=mesh['f'][:len(mesh['f'])*q//100])))
    snapshots=read(path/'stages.json') if (path/'stages.json').exists() else []
    if snapshots:
        events.append(dict(label='위 연산의 저장된 중간 형상',mesh=None))
    return events+snapshots


fields={'외곽 최대 mm':'bounds_mm','표면 표본 최대 mm':'surface_mm','표면 표본 수':'samples',
        '체적 오차 %':'volume_pct','최악 단면 차이 %':'area_pct','단면 경계 mm':'hd_mm',
        '차단된 관통선':'blocked','관통선 수':'rays','성분 수':'parts','입력 변수':'parameters',
        '명세 B':'input_bytes','호출문 B':'command_bytes','중간 입력 B':'expanded_bytes',
        '호출된 함수 줄':'code_lines','함수 소스 B':'code_bytes','저장 파일 B':'file_bytes',
        '초기화 ms':'init_ms','생성 ms':'gen_ms','저장 ms':'save_ms','검증 ms':'verify_ms',
        '생성까지 최대 MiB':'peak_gen_mib','전체 최대 MiB':'peak_all_mib'}


def build(out):
    cases=[]
    for mode,config in [('main','base'),('transfer','transfer')]:
        folder,=LAB.glob(mode+'-20*')
        for key,title,params,brief in read(HERE/(config+'.json')):
            if key=='arch':
                brief='벽 폭 3200, 높이 3000, 두께 200 mm. 바닥부터 1800 mm 위에 반원 아치를 붙여 관통.'
            entry=dict(id=key,title=title,group='기본' if mode=='main' else '배치 대조' if key=='turn90' else '전이',
                       brief=brief,params=params,runs=[])
            for variant in ('base','edit'):
                for arm in 'ABCD':
                    path=folder/f'{key}-{arm}-{variant}'
                    row=read(path/'score.json')
                    if variant=='edit':
                        entry['edit']={k:f"{params[k]} → {v} mm" for k,v in row['config']['p'].items() if v!=params[k]}
                    mesh=read(path/'geometry.json') if (path/'geometry.json').exists() else None
                    metrics={k:round(row[f],5) for k,f in fields.items() if row.get(f) is not None}
                    metrics['실측 m³']=round(row['volume']/1e9,6) if 'volume' in row else '미측정'
                    metrics['유효성']='통과' if row['valid'] else '미통과'
                    call=row.get('command','')
                    if arm=='D' and mode=='transfer':
                        call=call.replace('result=','g=construct.Ops()\nresult=')
                    inputs=dict(call=call,parameters=row['config']['p'],sha256=row.get('sha256'))
                    if (path/'commands.json').exists():
                        inputs['operations']=read(path/'commands.json')
                    inputs['sections']=row.get('slices')
                    code=(path/'used.py.txt').read_text('utf8') if (path/'used.py.txt').exists() else ''
                    code=code.replace(row.get('command',''),call,1)
                    entry['runs'].append({'arm':arm,'variant':variant,'pass':row['passed'],'metrics':metrics,
                         'reason':row['reason'],'mesh':mesh,'ops':row.get('ops',{}),'markers':row.get('markers',[]),
                         'code':'# 실행 진입 요약과 호출된 함수 원문 발췌 · 독립 실행용 파일은 연구 폴더 참조\n'+code,
                         'steps':steps(path,mesh),'input':inputs})
            cases.append(entry)
    folder,=LAB.glob('extra-20*')
    post,=LAB.glob('recheck-*/rechecked.json')
    checks=read(post)
    extra=dict(id='trapezoid',title='정사각형에서 사다리꼴로',group='보완',params=dict(a=800,H=1600,b=250),
               edit=dict(b=280),brief='사후 보완 · 윗면 반폭 600과 b, Y 범위 ±400. C 최초 판정은 재검산 전 결과다.',runs=[])
    for key,row in read(folder/'all.json').items():
        if not key.startswith('trapezoid-'):
            continue
        path=folder/key
        mesh=read(path/'geometry.json')
        cfg=row['config']
        metrics={k:round(row[f],5) for k,f in fields.items() if row.get(f) is not None}
        newer=checks['extra/'+key]['new']
        note=row['reason']
        if newer['passed']!=row['passed']:
            note='초기 단면 복원 실패 · 모서리 방향을 통일한 재검산 통과. 최초 판정 보존.'
            metrics['재검산 단면 차이 %']=round(newer['area_pct'],5)
            metrics['재검산 단면 경계 mm']=round(newer['hd_mm'],5)
        extra['runs'].append({'arm':cfg['arm'],'variant':cfg['variant'],'pass':row['passed'],'metrics':metrics,
                'reason':note,'mesh':mesh,'ops':row['ops'],'markers':row['markers'],
                'code':(path/'used.py.txt').read_text('utf8'),'steps':steps(path,mesh),
                'input':dict(parameters=cfg['p'],sha256=row['sha256'],sections=row['slices'])})
    cases.append(extra)
    cases.insert(0,cases.pop(next(i for i,c in enumerate(cases) if c['id']=='arch')))
    out.write_text(json.dumps(dict(cases=cases),ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf8')
    print(out,len(cases),out.stat().st_size)


if __name__=='__main__':
    build(LAB/'view.json')
