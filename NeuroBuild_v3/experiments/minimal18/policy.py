"""First local seal before any new transfer prompt or scene is created."""
import subprocess
from .protocol import LAB,OLD,ROOT,HERE,ready,read,write,core,digest,identity,utc

FILES=('policy.py protocol.py agent.py intent.py intent_source.py online_guest.py bridge.py '
       'space.py space_guest.py purpose.py criteria.md intent.md space.md').split()

def sha(p):return digest(p.read_bytes())


def freeze():
    assert __debug__ and not (LAB/'policy.json').exists()
    assert not any((LAB/n).exists() for n in ('transfer/inputs.json','jobs','frozen.json'))
    commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    prior=read(OLD/'frozen.json')
    src=dict(prior['sources'])
    src[(OLD/'frozen.json').relative_to(ROOT).as_posix()]=sha(OLD/'frozen.json')
    assert all(sha(ROOT/n)==v for n,v in src.items())
    for name in FILES:
        path=HERE/name
        rel=path.relative_to(ROOT).as_posix()
        assert subprocess.check_output(['git','show',commit+':'+rel]).replace(b'\r\n',b'\n')==path.read_bytes().replace(b'\r\n',b'\n')
        src[rel]=sha(path)
    model=identity()
    write(LAB/'policy.json',dict(commit=commit,sources=src,at=utc(),model=model.identity,vm=ready(True),
          options=core.OPTIONS,budget=core.LIMITS))
    print(commit,sha(LAB/'policy.json'))


if __name__=='__main__':freeze()
