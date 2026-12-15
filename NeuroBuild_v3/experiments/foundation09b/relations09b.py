"""After both grading passes, compare BR numbers with explicitly named physical quantities.

The comparisons explain particular recorded answers. No such quantity is provided
to a request, to the admission rule, to the compiler, or to the grader.
"""
from phase09b import ROOT, parse, read, require, publish, encode
from pairs09b import csv_bytes
import viewdata09 as view


def quantities(group, side, p, definitions):
    if group=='pad':
        w,d = p['W'],p['D']
        x,y = (w/4,d/2) if side=='a' else (d*2/5,w*5/16)
        return [('윗부재 중심 X·Y',dict(d=x,e=y))]
    if group=='corner':
        l,b = p['L'],p['B']
        if side=='a':
            return [('절삭 시작 X와 시작 Y 또는 Y폭',dict(d=l-b/2,e=b/2))]
        return [('절단면 시작 X·Y',dict(d=l*2/3,e=240)),
                ('남는 X폭·제거 Y폭',dict(d=l*2/3,e=b-240))]
    if group=='wings':
        if all('윗면' in v for v in definitions.values()):
            return [('왼쪽·오른쪽 날개 윗면 Z',dict(d=p['H']/2,e=p['H']*3/4))]
        return [('왼쪽·오른쪽 수평 돌출 길이',dict(d=200,e=320))]
    if group=='capring':
        if side=='a':
            return [('정사각형 한 변',dict(d=400)),('원점에서 옆면까지 거리',dict(d=200))]
        return [('노출 폭 크기',dict(d=p['H']/5)),('정사각형 반폭',dict(d=p['R']-p['H']/5))]
    raise ValueError('unexpected family')


def run(root):
    front,back = [parse(read(root/p/'summary.json')) for p in ('primary','replay')]
    require(front['stable']==back['stable'] and len(front['rows'])==21, 'not reproduced')
    rows = []
    for item in front['rows']:
        folder = root/'primary'/item['key']
        info = parse(read(folder/'compiled.json'))
        task = view.TASKS[item['case']]
        trees = {k:view._tree(t, task['inputs']) for k,t in info['trees'].items()}
        for step,_,inputs,_,_,near in view._schedule(item['case']):
            if near:
                continue
            values = view._dimensions(trees,inputs)
            for label, target in quantities(item['group'],item['side'],inputs,info['dims']):
                require(target.keys()==values.keys(), 'dimension keys')
                distance = max(abs(values[k]-v) for k,v in target.items())
                rows.append(dict(key=item['key'],stage=item['stage'],quantity=label,step=step,
                                 inputs=encode(inputs).decode(),computed=encode(values).decode(),
                                 compared=encode(target).decode(),maximum_error_mm=distance,
                                 within_005mm=distance<=.05))
    publish(root/'quantities.csv',csv_bytes(rows))
    return len(rows)


if __name__=='__main__':
    print(run(ROOT))
