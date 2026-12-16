"""The only eligible suffix of the frozen study. No new trial packets."""
import paths_r
import live13
from packets import LOAD, PILOT, setup
from schedule13 import schedule
from stage10 import require, sha, encode

FINGERPRINT = '413212d02d12a3f709f73cbd0b55a80b408159b7659bf867aecf9eac380b7e72'
USED = 95
TRIALS = 193
POSTS = 195
CUMULATIVE = dict(posts=292, generations=290, trials=288)
LIMITS = dict(preloads=1, pilots=1, trials=193, posts=195, generations=194)


def validate(plan):
    rest = schedule()[USED:]
    require(len(plan)==POSTS and list(plan)==[LOAD,PILOT,*(s['key'] for s in rest)],
            'recovery order or budget')
    require(all(plan[k]==v for k,v in setup().items()) and len(set(plan.values()))==POSTS,
            'setup drift or duplicate packets')
    require(rest[0]['key']=='f8-b-101-D'
            and [s['seed'] for s in rest]==[101]+[202]*96+[303]*96, 'suffix assignment')
    require(sha(encode([[k,sha(v)] for k,v in plan.items()])) == FINGERPRINT, 'changed packet bytes')
    return True


def from_original(plan):
    live13.validate(plan)
    keys = list(plan)
    prefix, suffix = keys[2:2+USED], keys[2+USED:]
    require(len(suffix)==TRIALS and not set(prefix).intersection(suffix)
            and prefix+suffix==[s['key'] for s in schedule()], 'partition')
    follow = {k:plan[k] for k in keys[:2]+suffix}
    validate(follow)
    require(not {sha(plan[k]) for k in prefix}.intersection(sha(follow[k]) for k in suffix),
            'repeated trial payload')
    return follow
