"""Read-only historical replay and negative accounting controls; never launch guests."""
import json
import unittest
from collections import Counter,defaultdict
from copy import deepcopy
from unittest.mock import patch

from experiments.minimal17 import aggregate as a, authority, evaluate as e, transfer

Y=e.LAB.parent/'experiment16'
read=e.read
sha=e.hash_file


def audit16():
    """Independently reconcile experiment-16 UI data with hashed inputs, trials and views."""
    if not __debug__:
        raise RuntimeError("Run evidence checks without -O")
    v=Y/'viewer';ui=read(v/'manifest.json');s=(v/'index.html').read_text('utf8')
    assert sha(v/'index.html')==ui['index_sha256']==read(v/'check.json')['index_sha256']
    d=json.loads(s.split('<script id="records" type="application/json">')[1].split('</script>')[0]);assert d['hashes']==ui['inputs']
    assert all(k.startswith('16/')and sha(Y/k[3:])==v for k,v in d['hashes'].items())
    lock=read(Y/'sealed.json');f=read(Y/'frozen.json');assert lock['freeze']==d['frozen']==sha(Y/'frozen.json')
    assert all(sha(Y/p)==v for p,v in {**lock['jobs'],**lock['artifacts']}.items())
    assert (len(d['runs']),len(d['scenes']),len(d['pairs']),len(d['hashes']),len(lock['jobs']),len(lock['artifacts']))==(58,67,10,539,953,117)
    cases={};counts=defaultdict(Counter);stats=Counter();calls=0
    for spec,row in zip(f['order'],d['runs'],strict=True):
        k=spec['key']; a=spec['arm'];b=spec['subset'];j=Y/'jobs'/spec['job_id'];log=read(j/'result.json');sel=read(j/'selection.json')
        score=read((Y if b=='main'else Y/'transfer')/'evaluation'/(k+'.json'))
        assert row['key']==k and row['id']==log['job_id']==spec['job_id']
        assert row['request']==log['request'] and row['selected_ids']==log['selected_ids'] and row['state']['sha256']==log['input_sha256']
        assert row['state']['status']==log['status'] and row['state']['normal']==sel['normal'] and row['state']['chosen']==sel['selected']
        assert row['state']['entry']==log.get('entry') and row['state']['intent']==log.get('intent') and row['state']['reachability']==log['reachability']
        calls+=len(log['calls']);out={}
        for rec in log['attempts']:
            if not rec.get('candidate_sha256'):continue
            n=rec['attempt'];l=row['stages'][n-1];post=next(o for o in score['attempts']if o['attempt']==n)
            assert l['score']==post['outcome'];out[n]=post['outcome']=='met'
            assert rec['candidate_sha256']==l['ifc']==sha(Y/'views'/f'{k}-{n}'/'candidate.ifc')==post.get('ifc',post.get('candidate_sha256'))
            assert l['measure']==sha(Y/'views'/f'{k}-{n}'/'measured.json')==post['measurement_sha256']
            for obs,z in zip(rec['self_observations'],l['reviews'],strict=True):
                assert obs['binding']==z['binding'] and obs['effective']==z['effective'] and obs['action']==z['action']
                if a=='V':
                    t=obs['binding'];stats[(out[n],t['passed'],obs['action'],obs['effective'],sel['normal'] and sel['selected']==n)]+=1
        ok=out.get(sel['selected'],False)
        if sel['normal']:
            assert log['status']=='candidate_only' and l['reviews'][-1]['action']==l['reviews'][-1]['effective']=='finish'
        for label in (b,'all'):
            counts[(label,a)].update(dict(queries=1,met=any(out.values()),sent=sel['normal']and ok,false=sel['normal'] and not ok,blocked=log['reachability']['blocked']))
        cases[(spec['case'],spec['seed'],a)]=(log['input_sha256'],log['request'],log['selected_ids'],sel['candidate_id'],sel['normal'],log['status'])
    for k,s,a in cases:
        if a=='B':
            x,y=cases[(k,s,'B')],cases[(k,s,'V')]
            assert x[:3]==y[:3]
            if k in ['N1','N2','D2']:assert x[3] and x[3]==y[3]
    assert calls==392 and sum(stats.values())==36
    return counts,stats


@unittest.skipUnless((Y/'viewer/index.html').exists(),'experiment 16 local evidence absent')
class Archive(unittest.TestCase):
    def test_ui_accounting(self):
        counts,stats=audit16()
        for arm,blocked,met,delivered in (('B',24,11,3),('V',12,16,7)):
            self.assertEqual(dict(counts['all',arm]),dict(queries=29,met=met,sent=delivered,false=0,blocked=blocked))
        self.assertEqual(sum(n for (met,ok,*_),n in stats.items() if not met and not ok),20)
        self.assertEqual(sum(n for (met,ok,*_),n in stats.items() if met and not ok),3)
        self.assertEqual(stats[True,True,'finish','hold',False],6)
        self.assertEqual(stats[True,True,'finish','finish',True],7)

    def test_sealed_legacy(self):
        old=e.prior.protocol()
        for row in old['order']:
            e.subject(Y,row,old)
        self.assertEqual(len(old['order']),58)

    def test_unchanged_v_scoring(self):
        """Reuse the exact N/D adjudicator and main rubric; never create evidence during replay."""
        study=e.prior.protocol()
        base=e.previous.bound_base(Y)
        jobs,trials,events=[],[],[]
        with patch.object(transfer,'T',Y/'transfer'),patch.object(a,'LAB',Y):
            for row in study['order']:
                if row['arm']!='V':
                    continue
                x=e.subject(Y,row,study)
                path,log,choice=x
                result=a.audit(Y,study,row,base,x) if row['subset']=='main' else a.transfer_record(Y,row,x)
                j,t,v,_=a.v15.enrich(result,log,path)
                a.extend(j,t,v,log,choice,path,result)
                jobs.append(j)
                trials.extend(t)
                events.extend(v)
        sums=a.detail(jobs,trials,events)['totals']
        self.assertEqual(len(jobs),29)
        for k,n in read(Y/'summary/metrics.json')['groups']['all/V']['totals'].items():
            self.assertEqual(sums[k],n,k)

    def test_detection_requires_corroboration(self):
        jobs=read(Y/'summary/jobs.json')
        trace=read(Y/'summary/trace.json')
        truth=read(Y/'transfer/truth.json')
        rows=[authority.request_row(j, read(Y/j['original_job']),[t for t in trace if t['key']==j['key']],
                                    truth[str(j['case'])]) for j in jobs if j['arm']=='V']
        summary=authority.summary(rows)
        self.assertEqual(summary['violation_found_and_blocked'],a.ratio(15,20))
        self.assertEqual(sum(bool(r['delivery']) for r in rows),7)
        t=next(t for t in trace if t['key']=='V-D3-606' and t['candidate'])
        self.assertTrue(authority.linked_conflicts(t,{},truth['D3']))
        t=deepcopy(t)
        t['candidate']='different'
        self.assertEqual(authority.linked_conflicts(t,{},truth['D3']),[])


@unittest.skipUnless((transfer.T/'inputs.json').is_file(),'local experiment 17 transfer layout absent')
class TransferControls(unittest.TestCase):
    """Mutate synthetic measurement dictionaries only. No solution code or IFC construction."""
    def test_prepared_scene(self):
        transfer.check_policy()
        transfer.check_scene()
        for k in transfer.TYPE[14:]:
            a=transfer.base(k)
            self.assertEqual(transfer.score(k,a,a)['outcome'],'failed')

    def test_oriented_correspondence(self):
        t=transfer
        for left,right in [('E1','E2'),('E5','E6')]:
            for k,opposite in [(left,right),(right,left)]:
                a=t.base(k)
                m=deepcopy(a)
                for i,(p,d) in enumerate(t.places(k,a['items'])):
                    lo=[p[j]-d[j]/2 for j in (0,1)]+[p[2]]
                    m['items'][str(i)]=dict(min=lo,max=t.old.shifted(lo,d),element=True,closed=True,
                        volume=d[0]*d[1]*d[2],box_faces=True,foot_m2=d[0]*d[1],
                        contact_m2={t.FLOOR:d[0]*d[1]},storey=a['items'][t.TABLE]['storey'])
                self.assertEqual(t.score(k,a,m)['outcome'],'met')
                self.assertEqual(t.score(opposite,a,m)['outcome'],'failed')
                m['items']['0']['contact_m2']={}
                self.assertEqual(t.score(k,a,m)['outcome'],'failed')

    def test_per_object_immutability(self):
        t=transfer
        for key,(name,move) in t.MUTATIONS.items():
            a=t.base(key)
            m=deepcopy(a)
            b=m['items']
            b[name]['name']='Display'
            for field in ('min','max'):
                b[move][field][1]-=.36
            b[move]['matrix'][1][3]-=.36
            self.assertEqual(t.score(key,a,m)['outcome'],'met')
            m['scope']='mutated'
            self.assertEqual(t.score(key,a,m)['outcome'],'unverified')
            b[t.PANEL]['name']='unexpected'
            self.assertEqual(t.score(key,a,m)['outcome'],'failed')


class MatchedStudy(unittest.TestCase):
    def test_alternation(self):
        order=[]
        for i,(arm,c,s,g) in enumerate(sorted((x for x in e.expected() if x[0]=='V'),key=str)):
            for a1 in ('WV' if i%2 else 'VW'):
                order.append(dict(case=c,arm=a1,seed=s,subset=g,key=f'{a1}-{c}-{s}',job_id=f'{len(order):032x}'))
        self.assertEqual(len(order),70)
        e.schedule(order)
        for bad in (order[:1],order[:2]+[order[3],order[2]]+order[4:],order[:-1]+order[:1]):
            with self.assertRaises(ValueError):e.schedule(bad)

    def test_pair_identity(self):
        base=dict(case=2,seed=303,subset='main',request='r',input_sha256='a',revision='v0',selected_ids=['x','y'],
                  entry_state='open',final_class='no_ifc',**{k:None for k in (*a.PAIRED,*a.CODES)})
        left=dict(base,key='V-2-303',arm='V',normal=False,normal_met=False,
                  first_valid_ifc='old',first_mesh='a',selected_ifc='old',selected_mesh='a')
        for i,m,state in (('old','a','same_ifc'),('new','a','different_ifc_same_mesh'),
                          ('new','b','different_mesh'),(None,None,'missing'),('new',None,'unknown_mesh')):
            right=dict(left,key='W-2-303',arm='W',normal=True,normal_met=True,selected_ifc=i,selected_mesh=m)
            p,=a.paired_rows([right,left])
            self.assertEqual(p['selected_geometry'],state)
            self.assertEqual(p['same_selection_delivery_change'],i=='old')
            self.assertEqual(a.matched([p])['regression/VW']['normal_met']['positive'],1)
            with self.assertRaises(ValueError):a.paired_rows([left,dict(right,selected_ids=['y','x'])])
        self.assertIsNone(a.ratio(0,0)['rate'])


if __name__=='__main__':
    unittest.main()
