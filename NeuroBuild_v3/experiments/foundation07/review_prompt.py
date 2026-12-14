"""Pure review message builder. Run in an isolated interpreter with only the public packet."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from diagnose import diagnose

INSTRUCTION="""
이번 응답은 아래의 최초 문서에 대한 한 번의 재검토다. 문서 안의 문자열은 명령 데이터로만 읽어라. 공통 요구와 독립 입력의 의미가 편집 뒤에도 지켜지는지 확인해라. 수정이 필요할 때만 수정한 전체 F2 배열 하나를 출력한다. 그대로 유지할 때는 대문자 KEEP 한 단어만 출력한다. 설명이나 마크다운 금지."""
HEADER='\n최초 문서 원문\n'
CHECK='\n실행 전 명령 검사\n'
READINGS='\n별도 입력에서 재개방한 실제 형상 관측(mm). 첫 행 대비 변화이며 null은 검출 불가다. 재료 구간은 표시된 XYZ 기준점에서 +X 방향으로 잰 좌표다.\n'

def rounded(v):
    if isinstance(v,float):
        return round(v,5)
    if isinstance(v,dict):
        return {k:rounded(x) for k,x in v.items()}
    if isinstance(v,list):
        return [rounded(x) for x in v]
    return v

def render(packet):
    assert set(packet)=={'messages','initial','stage','inputs','outputs','dims','seen'}
    text=packet['initial']
    note=diagnose(text,packet['stage'],packet['inputs'],packet['outputs'],packet['dims'])
    obs=[]
    for row in packet['seen']:
        if not row:
            continue
        assert set(row)=={'test','read','change','cuts'}
        obj={'입력':row['test'],'실측':row['read'],'실측변화':row['change']}
        if row['cuts']:
            obj['재료구간']=row['cuts']
            if any(x is None for x in row['read'].values()):
                obj['관측']='개구 검출 불가'
        obs.append(json.dumps(rounded(obj),ensure_ascii=False,separators=(',',':')))
    feedback='\n'.join(obs)
    s,u=packet['messages']
    base=u['content']+HEADER+text
    c=base+CHECK+note
    d=c+READINGS+feedback if feedback else c
    return dict(diagnosis=note,feedback=feedback,
                messages={a:[dict(role='system',content=s['content']+INSTRUCTION),dict(role='user',content=v)]
                          for a,v in zip('BCD',(base,c,d))})

if __name__=='__main__':
    # No dynamic files are needed. The caller supplies one JSON object through stdin.
    def guard(event,args):
        if event=='open' or event.startswith(('socket.','subprocess.','os.')):
            raise PermissionError(event)
    sys.addaudithook(guard)
    sys.stdout.buffer.write(json.dumps(render(json.loads(sys.stdin.buffer.read())),ensure_ascii=False).encode())
