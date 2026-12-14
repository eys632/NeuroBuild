"""Scoring-only inputs. None of these values are included in inference requests."""
# X, Y and a previously unseen valid pair. The public dict specifies variable order.
EDITS={
    'edge':(8247,1427,(7439,1137)),
    'mid':(8247,1427,(7439,1137)),
    'tube':(1673,191,(1349,157)),
    'kit':(657,963,(593,878)),
    'frame':(113,1247,(67,1093)),
    'notch':(3217,193,(2941,163)),
    'loft':(563,1517,(487,1381)),
    'flush':(637,1183,(457,927)),
    'center':(637,1183,(457,927)),
    'tee':(1417,1043,(937,807)),
    'sleeve':(547,893,(361,623)),
    'steps':(643,293,(473,213)),
    'pilot':(537,397,(633,427)),
}
# valid near boundary, invalid values, independent arithmetic for each task.
LIMITS={
 'edge':('L',4001,[4000,3999]),'mid':('L',4001,[4000,3999]),
 'tube':('a',70,[69,63]),'sleeve':('R',255,[254,237]),
}


def boundaries(case):
    if case in LIMITS:
        yield ('near','start',*LIMITS[case])
    if case in ('edge','mid'):
        yield ('wide','y','L',4428,[4427,4426])
        if case=='edge':
            yield ('thin','narrow','L',3840,[3839,3838])
        else:
            yield ('thin','narrow','L',4001,[4000,3999])


def sequence(case,original):
    x,y=original
    vx,vy,(hx,hy)=EDITS[case]
    # Both single-input edits for the extra combination are checked separately.
    plan=[('start',None,{}),('x','start',{x:vx}),('xy','x',{y:vy}),
          ('xy_y0','xy',{y:original[y]}),('xy_back','xy_y0',{x:original[x]}),
          ('y','start',{y:vy}),('yx','y',{x:vx}),('yx_x0','yx',{x:original[x]}),
          ('yx_back','yx_x0',{y:original[y]}),('extra_x','start',{x:hx}),('extra','extra_x',{y:hy})]
    if case in ('edge','mid'):
        plan.append(('narrow','start',{'w':839}))
    for step,parent,key,near,_ in boundaries(case):
        plan.append((step,parent,{key:near}))
    return plan


def allowed(case,p):
    if case=='edge':
        return p['L']-3000-p['w']>0
    if case=='mid':
        return min(p['L']-3000-p['w'],p['L']-4000,6000-p['w']-1000)>0
    if case=='tube':
        return p['a']>=70
    if case=='sleeve':
        return p['R']-60>=195
    return True
