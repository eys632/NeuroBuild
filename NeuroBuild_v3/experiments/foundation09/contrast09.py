"""Export one actual divergent single-edit measurement per reference pair. No CAD or model call."""
import csv
import io
import sys
from compat09 import LAB
from aids09 import PAIR
from linux09 import _read_json, _read, _publish

FIELDS = {'level':'하단 Z', 'crossbar':'아래 여백','pairgap':'왼쪽 여백','recess':'홈 중심 X',
          'capring':'윗부분 폭','shear':'변위 X','slot':'오른쪽 살 두께','tiers':'판 사이 빈 높이',
          'pad':'윗부재 중심 X','corner':'뒤쪽 남은 X폭','sleeve':'관 벽 두께','wings':'왼쪽 날개 밑면 Z'}


def observation(root,case,step,group):
    folder = root/case
    r = _read_json(folder/'result.json')
    assert r['success']
    state = r['steps'][step]
    obs = _read_json(folder/'work'/state['observer']/'observation.json')
    assert obs['pass']
    if group=='corner':
        value = obs['lines'][0]['intervals'][0][1]
    elif group=='wings':
        value = obs['lines'][0]['intervals'][0][0]
    else:
        value = next(x['actual'] for x in obs['metrics'] if x['label']==FIELDS[group])
    return state['edit'],value


def contrast(root):
    rows = []
    for g,(a,b) in PAIR.items():
        initial = [observation(root,c,'start',g)[1] for c in (a,b)]
        assert abs(initial[0]-initial[1])<=.05
        for step in ('x','y'):
            edit,x = observation(root,a,step,g)
            other,y = observation(root,b,step,g)
            assert edit==other
            if abs(x-y)>.05:
                name,v = next(iter(edit.items()))
                rows.append([g,a,b,FIELDS[g],round(initial[0],6),round(initial[1],6),name,v,round(x,6),round(y,6)])
                break
        else:
            raise ValueError('no measured single-edit difference: '+g)
    assert len(rows)==12
    return rows


if __name__=='__main__':
    label, = sys.argv[1:]
    assert label.isalnum()
    folder = LAB/'calibration'/label
    assert folder.resolve(strict=True)==folder
    rows = contrast(folder)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['기준 설계 쌍','첫 의도','둘째 의도','측정 항목 (mm)','최초 1','최초 2','편집 변수','편집값','편집 후 1','편집 후 2'])
    writer.writerows(rows)
    body = out.getvalue().encode('utf-8-sig')
    path = folder/'contrast.csv'
    if path.exists():
        assert _read(path)==body
    else:
        _publish(path,body)
    print(out.getvalue())
