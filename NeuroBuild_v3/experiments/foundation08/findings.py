"""Compact, anonymous tables for the report. Never publish raw replies or run directories."""
from base8 import *
from tables8 import grouped,values
import csv, json, statistics
import pairs8 as p

def extract(tag):
    base=LAB/'tables'/tag
    folders=LAB/tag
    raw=read(folders/'summary.json')
    counts=read(base/'counts.json')
    def records(part):
        path=base/(part+'.csv')
        assert sha(path)==counts['table_hashes'][part]['sha256']
        with path.open(encoding='utf-8-sig',newline='') as f:
            return list(csv.DictReader(f))
    tables={k:records(k) for k in 'totals individual swaps guards contrasts per_design calls'.split()}
    groups={}
    for scope in dict.fromkeys(x['scope'] for x in tables['totals']):
        def select(k):
            return [r for r in tables[k] if r['scope']==scope]
        selected={v['key'] for v in select('individual')}
        out=groups[scope]={}
        for r in select('totals'):
            arm=r['arm']
            cells=['parsed','linked','compiled','cad','solid','initial','valid','invalid_assigned','invalid_ok','success','both','distinct','all_seeds']
            out[arm]={k:int(r[k]) for k in cells}
            out[arm]['counts']=json.loads(r['by_group'])
            out[arm]['stages']=json.loads(r['stages'])
        for (a,),items in grouped(select('swaps'),'arm').items():
            out[a]['recovery']=dict(Counter(x['kind'] for x in items))
        for (a,),items in grouped(select('per_design'),'arm').items():
            out[a]['cost']={k:statistics.mean(float(x[k]) for x in items) for k in ('seconds','cad','prompt','output')}
            out[a]['cost']['median']=statistics.median(float(x['seconds'])+float(x['cad']) for x in items)
        for (a,),items in grouped(select('guards'),'arm').items():
            out[a]['guards']={k:sum(int(v[k]) for v in items) for k in
                ('assigned','reached','rejected','accepted','blocked','other','near_total','near_ok','near_reject','near_unmeasured','near_fail')}
        out['contrasts']={r['base']+'-'+r['next']:[int(r[k]) for k in ('keep','recover','loss','neither')] for r in select('contrasts')}
        for mode in ('R0','R1','G0','G1','G2'):
            section='relations' if mode[0]=='R' else 'geometry'
            answers=[v for k,v in raw[section].items() if k.split('/')[0] in selected and k.split('/')[1].startswith(mode)]
            if not answers:
                continue
            yes=[x for x in answers if x['stage']=='ok']
            item=out[mode]=dict(n=len(answers),ok=len(yes),fail=dict(Counter(x['stage'] for x in answers if x['stage']!='ok')))
            if mode.startswith('R'):
                item.update(values(answers,'initial all'))
                if mode=='R1':
                    trs=[x['trace'] for x in answers if x['trace']]
                    item.update(readable=len(trs),**values(trs,'direct both_sides coupled'))
                    vals=[abs(v['residual']) for x in yes for a in x['states'].values() for v in a['check'].get('checks',[])]
                    item.update(nchecks=len(vals),residual=max(vals,default=None))
            else:
                trc=[x['trace'] for x in answers if x['trace']]
                counts_list=[t['commands'] for t in trc if t['expanded']]
                auto=[sum(m['auto'] and m['op'] in ('+','-','*','/','sin','cos') for m in t['map']) for t in trc]
                item.update(values(trc,'parsed bound inline nested'))
                item.update(math=sum(v>0 for v in auto),math_total=sum(auto),
                    ok_math=sum(v>0 and t['expanded'] for t,v in zip(trc,auto)),
                    ok_nested=sum(bool(t['nested']) and t['expanded'] for t in trc),
                    auto_shapes=sum(t['nested'] for t in trc if t['expanded']),
                    commands=sum(counts_list),cmd_max=max(counts_list,default=None),
                    initial=sum(raw['sensors'][x['probe']][0]['ok'] for x in yes),
                    follows=sum(all(v['ok'] for v in raw['sensors'][x['probe']]) for x in yes))
    return groups

def summary(tag):
    groups=extract(tag)
    lock(LAB/'tables'/tag/'findings.json',groups)
    print(tag,[(k,x['R0G0']['both'],x.get('R1G2',{}).get('both')) for k,x in groups.items()])
    return groups

def markdown(groups):
    def write(cols,items):
        print('| '+' | '.join(cols.split())+' |')
        print('|:--|'+'--:|'*(len(cols.split())-1))
        for x in items:
            print('| '+' | '.join(str(v) for v in x)+' |')
        print()
    def cell(row,keys):
        return '·'.join(str(row[k]) for k in keys.split())
    def name(k):
        return k.replace('*','기')
    print('## 전체 조합별 실측 결과\n')
    print('기호 기는 사람이 작성한 기준 모듈이다. R기G0은 기준 관계식과 모델의 G0을 연결한 진단이다. 표의 집단 6·7은 기존 문제, 8은 신규 문제다. 개별은 각 36건, 동시는 18건, 종류와 전 시드 통과는 각 6쌍이 분모다.\n')
    print('앞 세 열은 두 모듈이 구문을 읽은 수, 참조·자료형 검사를 통과한 수, 최종 F2로 변환된 수다. 구문 통과에는 뒤에 자료형·수치 검사에서 멈춘 응답이 포함된다. 입체는 재개방 후 모든 출력에서 단일 폐합 실체를 확인한 수다. 유효는 최초를 포함한 전 편집과 보존, 거부는 배정된 무효 시험 전부를 올바르게 거부한 설계 수다. 개별 최종은 둘을 함께 요구한다.\n')
    arms=['R*G*','R0G*','R1G*','R*G0','R*G1','R*G2','R0G0','R0G1','R0G2','R1G0','R1G1','R1G2']
    for scope in '876':
        print('### 집단 '+scope+'\n')
        print('오른쪽 분포는 '+', '.join(next(iter(groups[scope].values()))['counts'])+' 순서로 각 쌍의 동시 통과 시드 수다.\n')
        lines=[]
        for a in arms:
            v=groups[scope][a]
            lines.append([name(a),v['parsed'],v['linked'],v['compiled'],v['solid'],v['initial'],v['valid'],
                       str(v['invalid_ok'])+'/'+str(v['invalid_assigned']),v['success'],v['both'],v['distinct'],v['all_seeds'],
                       '·'.join(map(str,v['counts'].values()))])
        write('조합 구문 연결 변환 입체 최초 유효 거부 개별 동시 종류 전시드 분포',lines)
    print('## 같은 문제와 시드를 짝지은 변화\n')
    print('각 칸은 양쪽 통과·회복·손실·공동 실패 순이다. 네 수의 합은 18이다. 오른쪽 끝이 신규 문제다.\n')
    write('전환 기존6 기존7 신규8',[[name(a).replace('-','→')]+['·'.join(map(str,groups[s]['contrasts'][a])) for s in '678']
            for a in groups['8']['contrasts'] if a=='R0G0-R1G2' or not a.endswith('G2') or 'G0-' not in a])
    print('## 한 모듈씩 기준으로 교체한 결과\n')
    print('모델 조합이 실패한 개별 설계 중 R 교체로만 회복·G 교체로만 회복·어느 한 쪽을 바꿔도 회복·둘 다 교체해야 회복한 수다. 각 칸의 합은 해당 조합의 36건 중 실패 건수다. 상쇄 의심은 모델 조합이 통과했으나 한 부분을 기준으로 바꾸면 실패한 수를 집단별로 나타낸다.\n')
    lines=[]
    for a in arms[6:]:
        rows=[groups[s][a]['recovery'] for s in '678']
        lines.append([a]+['·'.join(str(x.get(k,0)) for k in ['replace_R','replace_G','either','replace_both']) for x in rows]
                     +['·'.join(str(x.get('cancellation_check',0)) for x in rows)])
    write('조건 기존6 기존7 신규8 상쇄의심',lines)
    print('## 무효 편집과 인접 유효 경계\n')
    print('한 칸의 앞쪽은 무효 배정·도달·정상 거부·오수락·기타 실패·미도달이다. 뒤쪽은 인접 유효 통과·오거부·그 외 미달·미도달이다. 입력 단위 반복을 합한 수이며 한 설계에 여러 입력이 있다. 도달 0의 거부율은 계산할 수 없다. 과제별 내역은 guards.csv에 있다.\n')
    for s in '876':
        write('집단'+s+' 무효입력 인접유효',[[name(a),cell(groups[s][a]['guards'],'assigned reached rejected accepted other blocked'),
                cell(groups[s][a]['guards'],'near_ok near_reject near_fail near_unmeasured')] for a in arms])
    print('## 형상 명령을 얼마나 줄였는가\n')
    print('문법은 바깥 명령을 읽은 수, 전개는 G만 F2로 변환한 수다. 산식·중첩은 변환을 마친 응답 중 실제로 자동 산술 명령·익명 형상을 하나 이상 만든 수다. 평균과 최대는 변환한 G 기준이다. 시작과 변화는 배정 18개 중 별도 중간 치수 시험의 첫 실측과 모든 변화량까지 맞은 수다.\n')
    lines=[]
    for s in '876':
        for a in ['G0','G1','G2']:
            v=groups[s][a]
            lines.append([s+' '+a,v['parsed'],v['bound'],v['ok'],v['ok_math'],v['ok_nested'],
                        round(v['commands']/v['ok'],2) if v['ok'] else '—',v['cmd_max'] or '—',v['initial'],v['follows']])
    write('집단·조건 문법 연결 전개 산식 중첩 평균명령 최대명령 시작 변화',lines)
    print('## 개별 설계당 비용 추정\n')
    print('각 조합에 R 한 번, 두 의도가 공유한 G 한 번의 대기 시간 전액과 그 문서의 CAD 작업 경과시간을 부과했다. 각 열은 36건의 평균이며 단위는 초다. CAD 작업은 생성과 재개방 및 판정 시간을 포함하고 중간 치수 별도 진단은 제외한다. 실행 전 탈락한 경우 CAD는 0이다. 작업이 병렬로 겹치므로 실제 전체 경과시간과 다르다.\n')
    write('조합 기존6모델 기존6CAD 기존7모델 기존7CAD 신규8모델 신규8CAD',
        [[a]+[round(groups[s][a]['cost'][k],2) for s in '678' for k in ('seconds','cad')] for a in arms[6:]])

if __name__=='__main__':
    if sys.argv[1:]==['markdown']:
        markdown(read(LAB/'tables/primary/findings.json'))
    else:
        for tag in sys.argv[1:]:
            summary(tag)
