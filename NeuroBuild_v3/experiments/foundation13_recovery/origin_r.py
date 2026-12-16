"""Verify p01 strictly as an interrupted run. No device or service required."""
import json
from pathlib import Path
from zipfile import ZipFile

from paths_r import ORIGINAL, ROOT
from plan_r import USED, from_original
from stage10 import encode, require, sha, source
import partial13
import proof13
import run13

BASE = 'dbaa4fab6ec716f4b0a555eaea795a4cb3ffaef3'
SEAL = 'd9d0459f73afdad72df3cfa78ecce581269b6c81303141fa89b6a40734e9d6ab'
ZIP = '03bf9dee87e4812bbccadda94b2e11e13fd0b6fdd8693f97955c66af7e1fd41d'
GRADE = '14d553599dc0862e8f35d89ea5d8f41218e90ec2d6afea4bdd6b4ce3f58c227f'


def original_zip():
    path = ORIGINAL/(ORIGINAL.name+'-partial-evidence.zip')
    require(sha(source(path)) == ZIP, 'archive fingerprint')
    with ZipFile(path) as z:
        entries = [line.split('  ',1) for line in z.read('SHA256SUMS').decode().splitlines()]
        names = [name for _,name in entries]
        require(z.testzip() is None and len(entries)==len(set(names))==678
                and z.namelist()==names+['SHA256SUMS'], 'archive manifest')
        for digest, name in entries:
            local = ROOT/name
            require(not Path(name).is_absolute() and '..' not in Path(name).parts
                    and local.resolve(strict=True)==local
                    and (local.is_relative_to(ORIGINAL) or local.is_relative_to(run13.HERE)
                         or local==ROOT/'docs/foundations/13_results.md'), 'unexpected archive entry')
            raw = z.read(name)
            require(sha(raw)==digest and source(local)==raw, 'archived source or evidence changed')


def verified_original():
    original_zip()
    seal, plan, bundle = run13.read_seal()
    require(seal==SEAL, 'original seal')
    records = proof13.read_prefix(seal, plan)
    follow = from_original(plan)
    require(list(records)==list(plan)[:2+USED], 'unexpected cumulative usage')
    main = {k:records[k] for k in list(plan)[2:2+USED]}
    raw = source(ORIGINAL/'partial-primary.json')
    require(sha(raw)==GRADE and raw==source(ORIGINAL/'partial-replay.json'), 'partial grade')
    data = json.loads(raw)
    audit = proof13.verified(seal, plan, data['rows'])
    require(audit==source(ORIGINAL/'service-audit.json'), 'original monitor evidence')
    require(data['status']=='interrupted' and data['complete'] is False
            and data['unattempted']==list(follow)[2:], 'suffix not proven')
    rows = partial13.score_observed(main, bundle)
    stats = {m:partial13.summary(rows,m) for m in partial13.MODES}
    require(encode(rows)==encode(data['rows']) and encode(stats)==encode(data['summary'])
            and sha(encode(stats))==data['summary_sha256'], 'original reproduction')
    for i, (key, row) in enumerate(main.items()):
        raw = source(ORIGINAL/f'live/journal/main/{i:03d}.response')
        require(sha(raw)==row['response_sha'] and sha(plan[key])==row['request_sha']
                and (row['stage']=='truncated' or json.loads(raw)['message']['content']==row['text']),
                'wire-to-row mismatch')
    return plan, bundle, main, rows
