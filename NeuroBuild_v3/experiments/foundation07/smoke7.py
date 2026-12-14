"""Independent connectivity check for the study 7 local server only."""
from common7 import MODEL,LAB,tr,save

def main():
    dest=LAB/'smoke'
    assert not dest.exists()
    item=tr.identity()[MODEL]
    body=tr.payload(MODEL,[dict(role='user',content='연결 점검. OK 한 단어만 답해 줘.')],47)
    result=tr.call(dest,body)
    assert result['stage']=='ok'
    ps=tr._get('ps')
    assert any(x['digest']==item['digest'] and x['context_length']==16384 for x in ps['models'])
    save(dest/'context.json',dict(item=item,ps=ps))
    print(result['stage'],result['seconds'],ps)

if __name__=='__main__':
    main()
