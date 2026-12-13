"""Development replay on *published* study 17 records. Run with --guest only after isolation."""
import unittest,sys
from copy import deepcopy
from .protocol import LAB,OLD,read,write,ready,fingerprint
from . import intent,agent,bridge
from experiments.minimal16 import invariants
from experiments.minimal16.intent import seal


def log(key):
    path=next(z['job_id'] for z in read(OLD/'frozen.json')['order'] if z['key']==key)
    return read(OLD/'jobs'/path/'result.json')


def derive(j):
    items={x['guid']:x for x in j['survey']['objects']}
    return intent.assemble(j['entry'],items,j['catalog'],dict(j['intent']['proposal'],actions=[]))


class Study(unittest.TestCase):
    def test_wrong_subject_scope_and_magnitude(self):
        for name in ('W-E1-707','W-E3-707','W-E5-707'):
            t=derive(log(name))
            for field in ('restrictions','operations','requirements'):
                fake=deepcopy(t)
                if not fake[field]:continue
                fake[field].pop()
                fake['closure']=fingerprint([fake[k] for k in intent.CLOSURE])
                self.assertFalse(intent.valid(seal(fake),t['request'],t['selection'],t['base']))

    def test_whole_conditions_first(self):
        t=derive(log('W-E1-707'))
        info=dict(request=t['request'],api={'examples':'x'*5000})
        msg,trace=agent.design_packet(info,t,[],dict(code='z\n'*12000,measured={'keep':['C3']}))
        self.assertEqual(msg['contract'],intent.summary(t))
        self.assertTrue(trace['omitted'] and trace['original_verbatim'])
        self.assertEqual(msg['previous']['measured']['keep'],['C3'])

    def test_no_score_in_online_engine(self):
        for name in ('agent','bridge','online_guest','intent','intent_source','space','space_guest'):
            text=(bridge.HERE/(name+'.py')).read_text('utf8')
            for word in ('evaluate_guest','historical_brief','contrast/','transfer/','truth.json'):
                self.assertNotIn(word,text)

def guest():
    ready()
    events=[];rows=[]
    with bridge.isolated(True,events) as engine:
        for key in ('W-E1-707','W-5-101','W-N6-404'):
            j=log(key);r=j['attempts'][0]
            invariants.validate(r['measurement'],source=j['input_sha256'],candidate=r['candidate_sha256'],
                                selected=j['selected_ids'],live=True)
            _,_,v=engine.assess(j['intent'],r)
            saved=r['self_observations'][0]['binding']
            assert all(v[k]==saved[k] for k in ('checks','explanation','passed','violations','object_proof'))
    with bridge.isolated(False,events) as engine:
        for key in ('W-E1-707','W-E3-707','W-E5-707','W-5-101','W-N6-404','W-D1-606'):
            j=log(key)
            t=derive(j)
            r=deepcopy(j['attempts'][0])
            r.pop('evidence_binding',None)
            _,d,v=engine.assess(t,r)
            agent.packet(t,d,v)
            assert v['passed']==(key in ('W-N6-404','W-D1-606'))
            # Negative control. Even an all-positive model claim and complete citations
            # cannot convert wrong physical placement or a wrong use into a handoff.
            claim=dict(checks=[dict(part=q,finding='supported',refs=['F'+str(i)])
                for i,q in enumerate(d['parts'])],action='finish',evidence='indicated facts',
                role='target' if t['permissions'] else 'reference' if t['selection'] else 'none')
            assert (agent.prior.control(claim,t,d,v)['effective']=='finish')==v['passed']
            claim['checks'][0]['refs']=['F999']
            assert agent.prior.control(claim,t,d,v)['effective']!='finish'
            try:engine.assess(t,dict(r,evidence_binding='stale'))
            except ValueError:pass
            else:raise AssertionError('stale')
            rows.append(dict(key=key,source=j['input_sha256'],candidate=r['candidate_sha256'],
                             measured=agent.measured(v),packet_bytes=agent.size(d),reasons=v['reasons']))
    write(LAB/'development'/('checks-'+events[0]['job']+'.json'),dict(events=events,rows=rows))
    print('old passes reproduced 3; new positive and negative checks',len(rows),flush=True)


if __name__=='__main__':
    if '--guest' in sys.argv:guest()
    else:unittest.main()
