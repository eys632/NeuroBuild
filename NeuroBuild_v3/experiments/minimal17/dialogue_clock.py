"""One-off timing adapter. Do not invoke any interrupted call a second time."""
from datetime import datetime,timezone
from pathlib import Path
from .dialogue import (OUT, check, core, read, write, immutable, h, require, utc,
                       new_event, questions)
from .agent import Job as Timed


def continue_batch():
    fixed,_=check()
    first=OUT/'jobs'/fixed['order'][0]/'result.json'
    raw=OUT/'interruption'/'running.json'
    if not raw.exists():
        require(len(list((OUT/'jobs').glob('*/result.json')))==1,'multiple entries')
        immutable(raw,first.read_bytes())
    log=read(raw)
    require(log['status']=='running' and len(log['calls'])==1 and len(log['events'])==1,
            'unexpected state at timer failure')
    path=OUT/'interruption'/'timer.json'
    if not path.exists():
        write(path,dict(at=utc(),initial=h(raw),adapter=h(Path(__file__)),
            source=h(Path(__file__).parents[1]/'minimal13'/'agent.py'),register=h(OUT/'frozen.json'),
            reason="AttributeError on core.Job.elapsed after the first call was persisted",
            disposition='Infrastructure failure included. No replay. First wall time bounded by last original persisted write.',
            first_persisted_at=datetime.fromtimestamp(first.stat().st_mtime,timezone.utc).isoformat()))
    notice=read(path)
    require(notice['initial']==h(raw) and notice['adapter']==h(Path(__file__)) and
            notice['register']==h(OUT/'frozen.json'),'timing adapter drift')
    if h(first)==h(raw):
        elapsed=datetime.fromisoformat(notice['first_persisted_at'])-datetime.fromisoformat(log['created_at'])
        log.update(status='infrastructure_failed',error=notice['reason'],finished_at=notice['at'],
                   duration_ms=round(elapsed.total_seconds()*1000),interruption=h(path))
        new_event(log['events'],'recorded_interruption',dict(notice=h(path)))
        core.save(first,log)
    require(read(first)['interruption']==h(path),'missing original failure')
    # In-memory meter only. Keep the entry implementation and solver files sealed.
    require('elapsed' not in core.Job.__dict__,'unexpected timer')
    core.Job.elapsed=Timed.elapsed
    try:
        questions()
    finally:
        del core.Job.elapsed


if __name__=='__main__':
    continue_batch()
