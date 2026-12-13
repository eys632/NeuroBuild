"""Standalone recount from the embedded JSON. Python standard library; no rendering or geometry."""
import collections,itertools,json,statistics,sys
from pathlib import Path

def ratio(n,d):
    return dict(n=n,d=d,rate=n/d if d else None)


def group(rows):
    def n(k):return sum(bool(x[k]) for x in rows)
    def sumcost(k):return sum(x['cost'][k] for x in rows)
    def med(rows):return statistics.median(x['cost']['ms'] for x in rows) if rows else None
    good=[x for x in rows if x['normal_met']]
    normal=[x for x in rows if x['normal']]
    return dict(total=len(rows),unique=len({x['request'] for x in rows}),
        delivered=ratio(len(good),len(rows)),wrong_all=ratio(n('normal_bad'),len(rows)),
        wrong_delivered=ratio(n('normal_bad'),n('normal')),
        uses=dict(collections.Counter(x['purpose'] for x in normal)),
        successful_types=len({x['request'] for x in good}),
        original_scoring=sum(x['normal'] and x['raw_selected'] for x in rows),
        **{k:n(k) for k in ('normal','normal_met','normal_bad','blocked','no_submission','first_met',
            'first_valid_met','ever_valid','ever_met','selected_met','loss','withheld','retried','extra_met',
            'from_invalid','from_valid','created_valid_after_invalid','raw_first','raw_ever','raw_selected',
            'proposed','used','accepted','after_tool_met','forbidden_normal')},
        failed_first=len(rows)-n('first_met'),followups=sum(x['followups'] for x in rows),
        failed_types=len({x['request'] for x in rows if not x['first_met']}),
        retried_types=len({x['request'] for x in rows if x['retried']}),
        recovered_types=len({x['request'] for x in rows if x['extra_met']}),
        status=dict(collections.Counter(x['status'] for x in rows)),
        cause=dict(collections.Counter(x['reason'] for x in rows)),
        median_ms=med(rows),successful_median_ms=med(good),
        success_total_ms=sum(x['cost']['ms'] for x in good),
        cost={k:sumcost(k) for k in rows[0]['cost']})


def paired(rows):
    out={}
    for a,b in ('WG','GT','WT'):
        def index(arm):return {(r['case'],r['seed']):r for r in rows if r['arm']==arm}
        left,right=index(a),index(b)
        assert left.keys()==right.keys()
        detail={}
        for metric in ('first_met','ever_met','normal_met','normal_bad','extra_met','raw_first','raw_ever'):
            diffs=[int(right[k][metric])-int(left[k][metric]) for k in left]
            detail[metric]=dict(gain=diffs.count(1),loss=diffs.count(-1),same=diffs.count(0))
        out[a+b]=detail
    return out


def repair(rows):
    used=[x for x in rows if x['tool_called']]
    accepted=[x for x in used if x['arguments_accepted']]
    matched=[x for x in accepted if x['subjects_matched']]
    return dict(n=len(rows),recovered=sum(bool(x['recovered']) for x in rows),
        trend=dict(collections.Counter(x['trend']for x in rows)),
        lost=dict(collections.Counter(k for x in rows for k in x['lost'])),
        identical={k:[sum(x[k] is True for x in rows),sum(x[k] is not None for x in rows)]
                   for k in ('duplicate','same_ifc','same_mesh')},
        proposed=ratio(sum(bool(x['tool_proposed']) for x in rows),len(rows)),
        used=ratio(len(used),len(rows)),accepted=ratio(len(accepted),len(used)),
        subjects=ratio(len(matched),len(accepted)),
        position_after=ratio(sum((x['after'] or {}).get('zero') is True for x in used),len(used)),
        full_after=ratio(sum(bool(x['recovered']) for x in used),len(used)),
        cost={k:sum(x[k] or 0 for x in rows)for k in ('calls','prompt','generated','inference_ms','execution_ms','total_ms')})


def controls(rows):
    return dict(n=len(rows),**{name:sum((x['positive'],x['negative'])==test for x in rows)
        for name,test in [('positive_only',(True,False)),('both',(True,True)),
                          ('neither',(False,False)),('negative_only',(False,True))]},
        hit=ratio(sum(x['hit'] for x in rows),len(rows)),
        cost={k:sum(x[k] for x in rows) for k in ('elapsed_ms','calls','generated','input_tokens','inference_ms')})


def recount(data):
    assert len(data['main'])==len({r['key'] for r in data['main']})==141
    for key,arms,n in (('repair','GT',13),('comparison','WG',33)):
        assert len({x['key'] for x in data[key]})==n
        assert len(data[key])==len({(x['key'],x['arm']) for x in data[key]})==2*n
        assert {x['arm'] for x in data[key]}==set(arms)
    result=dict(main={},paired={},repair={},comparison={})
    for cohort,n in (('regression',29),('exposed',6),('fresh',12),('all',47)):
        rows=[x for x in data['main'] if x['cohort']==cohort or cohort=='all']
        result['paired'][cohort]=paired(rows)
        for arm in 'WGT':
            subset=[x for x in rows if x['arm']==arm]
            assert len(subset)==n
            for x in subset:
                assert x['normal_met']==(x['normal'] and x['selected_met'])
                assert x['normal_bad']==(x['normal'] and not x['selected_met'])
                assert x['extra_met']==(x['ever_met'] and not x['first_met'])
            result['main'][cohort+'/'+arm]=group(subset)
    for groupname in ('position','other','auxiliary','new','main'):
        for arm in 'GT':
            rows=[x for x in data['repair'] if x['arm']==arm and (x['subset']==groupname or
                groupname=='main' and x['subset'] in ('position','other'))]
            result['repair'][groupname+'/'+arm]=repair(rows)
    for cohort in ('PJ','K','P','J'):
        for arm in 'WG':
            rows=[x for x in data['comparison'] if x['arm']==arm and x['key'][0] in cohort]
            result['comparison'][cohort+'/'+arm]=controls(rows)
    result['physical']={k:sum(x['cost'][k]-(x['common'].get(k,0) if x['arm']=='T' else 0)
                    for x in data['main']) for k in data['main'][0]['cost']}
    return result


def load(path):
    content=Path(path).read_text('utf8')
    if content.lstrip().startswith('{'):return json.loads(content)
    import re
    for found in re.finditer(r'<script\b[^>]*type=["\x27]application/json["\x27][^>]*>(.*?)</script>',content,re.S|re.I):
        candidate=json.loads(found[1])
        if isinstance(candidate,dict) and 'main' in candidate:return candidate
    raise ValueError('Use the review data JSON')


if __name__=='__main__':
    print(json.dumps(recount(load(sys.argv[1])),ensure_ascii=False,indent=2))
