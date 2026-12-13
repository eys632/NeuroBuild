"""Commit policy before independent transfer preparation."""
import subprocess
from .protocol import HERE,ROOT,LAB,OLD,digest,read,write,identity,ready,utc,core
def freeze():
    assert __debug__
    files=[HERE/n for n in ('policy.py','verifier.py','intent.py','protocol.py','agent.py','criteria.md','test_control.py')]
    git=lambda *args:subprocess.check_output(['git',*args],cwd=ROOT)
    commit=git('rev-parse','HEAD').decode().strip()
    sources=dict(read(OLD/'frozen.json')['sources'])
    for p in files:
        name=p.relative_to(ROOT).as_posix()
        assert git('show',commit+':'+name).replace(b'\r\n',b'\n')==p.read_bytes().replace(b'\r\n',b'\n')
        sources[name]=digest(p.read_bytes())
    assert all(digest((ROOT/p).read_bytes())==h for p,h in sources.items())
    write(LAB/'policy.json',dict(commit=commit,sources=sources,at=utc(),model=identity().identity,vm=ready(),
               options=core.OPTIONS,budget=core.LIMITS))
    print(commit,digest((LAB/'policy.json').read_bytes()))
if __name__=='__main__':freeze()
