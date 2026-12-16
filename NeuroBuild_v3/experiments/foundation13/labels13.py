"""Read-only exploratory counts for the observed valid JSON, including disallowed names."""
from collections import Counter
import json
import paths13
from input13 import bases, aligns
from stage10 import require


def _unique(pairs):
    require(len(pairs)==len(dict(pairs)), 'duplicate diagnostic key')
    return dict(pairs)


def labels(rows, bundle):
    """Do not execute or repair an invalid command. Inspect just the two labels."""
    counts = {a:Counter() for a in 'ABCD'}
    rejected, decoded = {}, []
    for r in rows:
        if r['status'] != 'unchanged':
            # No interpretation of a corrected command as original JSON.
            decoded.append(None)
            continue
        o = json.loads(r['raw'], object_pairs_hook=_unique)
        require(type(o) is dict and set(o)=={'base','align','offset'}
                and o['base'] in bases('D') and o['align'] in aligns('D'), 'different vocabulary')
        decoded.append(o)
        a = r['arm']
        goal = bundle['specs'][str(r['family'])][r['intent']]
        invalid = [k for k, allowed in [('base',bases(a)),('align',aligns(a))] if o[k] not in allowed]
        require(bool(invalid) != r['official']['format_ok'], 'failure beyond the choice list')
        both = all(o[k] == goal[k] for k in ('base','align'))
        c = counts[a]
        c.update(json=1, base=o['base']==goal['base'], align=o['align']==goal['align'], both=both,
                 invalid_both=both and bool(invalid), forbidden_base='base' in invalid,
                 forbidden_align='align' in invalid, joint_base=o['base']=='frame.joint',
                 joint_align=o['align']=='joint', number=type(o['offset']) in (int,float))
        if invalid:
            rejected[r['key']] = dict(base=o['base'], align=o['align'], outside=invalid)
    counts4 = Counter()
    for j in range(0,len(rows)-3,4):
        block = decoded[j:j+4]
        if any(v is None for v in block):
            continue
        counts4.update(n=1, same_faces=len({(v['base'],v['align']) for v in block})==1,
                       same_command=all(v==block[0] for v in block),
                       same_bytes=len({r['before'] for r in rows[j:j+4]})==1)
    return dict(arms=counts, blocks=counts4, rejected=rejected)
