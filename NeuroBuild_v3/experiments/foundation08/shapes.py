"""Compile only explicitly specified G operations into the pinned F2 data language."""
from pathlib import Path
import json
import math
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'foundation06'))
import interface as old
from interface import Problem, require, lang

MODES = ('G0', 'G1', 'G2')
LIMIT = 24576
SCALAR = """앞서 정의한 이름과 입력만 참조. 수치 인수와 벡터의 각 수치 성분에는 숫자, "@이름" 또는 산식 문자열을 쓸 수 있다. 산식은 십진수, 이미 정의한 수치 이름(@ 생략 가능), + - * /, 괄호와 도 단위 sin, cos만 쓴다. 곱셈은 *로 표시한다. 한 식당 200자, 16연산 이내다. 산술은 안쪽부터 자동으로 명령으로 펼친다."""
NEST = """단면·입체 인수에는 앞선 "@이름" 대신 그 형상을 만드는 연산 객체를 바로 넣을 수 있다. 안쪽 객체는 id만 생략하고 op와 모든 인수는 그대로 쓴다. 8단계까지 중첩할 수 있다. 최상위 명령은 항상 id가 필요하다. 공유할 형상은 앞에서 이름을 붙여 정의한다."""


def messages(mode, t, dims, common):
    """Same public inputs, output, single public example and guard across all arms."""
    require(mode in MODES, 'G mode')
    packet = old.messages('G', t, dims, common)
    if mode == 'G0':
        return packet
    system = packet[0]['content']
    syntax = next(line for line in system.splitlines() if line.startswith('앞서 정의한 이름과 입력만 참조.'))
    # Re-express only the existing worked example.
    example = lang.emit('F2', old.spec.EXAMPLE)
    _, guard, profile, body = json.loads(example)
    body['vector'][2] = 't*3'
    rules = SCALAR + '\n'
    if mode == 'G2':
        body['profile'] = {k: v for k, v in profile.items() if k != 'id'}
        rows = [guard, body]
        rules += NEST
    else:
        rows = [guard, profile, body]
        rules += '단면·입체 인수는 앞서 정의한 형상의 "@이름"만 쓴다.'
    rules += ' 펼친 뒤의 산술·형상·비교를 모두 합해 64명령 이내다.'
    formatted = '[\n' + ',\n'.join(json.dumps(row, separators=(',', ':')) for row in rows) + '\n]'
    require(system.count(example) == 1, 'public example mismatch')
    packet[0]['content'] = system.replace(syntax, rules).replace(example, formatted)
    return packet


def _strings(value, depth=0):
    """Reserve even undeclared names so an auto ID never resolves a bad model reference."""
    require(depth <= 16, 'input depth', 'range')
    if isinstance(value, list):
        for x in value:
            yield from _strings(x, depth + 1)
    elif isinstance(value, dict):
        for x in value.values():
            yield from _strings(x, depth + 1)
    elif isinstance(value, str):
        value.encode('utf8')
        yield value
    elif type(value) is float:
        require(math.isfinite(value), 'nonfinite input', 'range')


def _refs(x):
    if type(x) is list:
        for item in x:
            yield from _refs(item)
    elif type(x) is str and x.startswith('@'):
        yield x[1:]


class _Expand:
    def __init__(self, mode, source, inputs, outputs, trace):
        self.mode, self.trace = mode, trace
        self.numbers = set(inputs)
        self.taken = set(inputs) | set(outputs)
        for s in _strings(source):
            self.taken.update(re.findall(lang.ID, s))
        self.rows = []
        self.serial = 0

    def append(self, op, args, path, name=None):
        if len(self.rows) >= 64:
            self.trace.update(limit='expanded_commands', commands=65)
            raise Problem('expansion', 'expanded G exceeds 64 commands')
        auto = name is None
        if auto:
            while 'tmpG' + str(self.serial) in self.taken:
                self.serial += 1
            name = 'tmpG' + str(self.serial)
            self.taken.add(name)
        self.rows.append([name, [op, *args]])
        self.trace['commands'] = len(self.rows)
        self.trace['map'].append(dict(id=name, path=path, op=op, auto=auto,
                                      refs=list(_refs(args)), outputs=[]))
        return '@' + name

    def arithmetic(self, tree, path):
        if type(tree) is not tuple:
            return tree
        op, *children = tree
        args = [self.arithmetic(x, path) for x in children]
        return self.append(op, args, path)

    def scalar(self, value, path):
        if type(value) is not str or re.fullmatch('@' + lang.ID, value):
            return value
        self.trace['inline'] += 1
        require(len(value) <= 200, 'expression length/type')
        # Only a complete prefixed identifier may lose its @. Do not join tokens.
        def unprefix(match):
            key = match[1]
            require(key in self.numbers, 'invalid input ' + key, 'types')
            require(not (key in ('sin','cos') and value[match.end():].lstrip().startswith('(')),
                    'function reference')
            return key
        expr = re.sub(r'(?<![a-zA-Z0-9_@.])@(' + lang.ID + r')(?![a-zA-Z0-9_])', unprefix, value)
        tree = old.parse_expr(expr, self.numbers)
        out = self.arithmetic(tree, path)
        self.trace['expressions'].append(dict(path=path, text=value, value=out))
        return out

    def argument(self, value, kind, path, depth):
        self.trace['at'] = path
        if kind == 'v' and type(value) is list:
            require(len(value) == 3, 'expected vector', 'types')
            return [self.argument(x, 'n', f'{path}[{i}]', depth) for i, x in enumerate(value)]
        if kind == 'n':
            return self.scalar(value, path)
        if kind in 'ws' and type(value) is dict and self.mode == 'G2':
            self.trace['nested'] += 1
            require(depth < 8, 'shape nesting limit', 'range')
            op = value.get('op')
            require(type(op) is str and op in lang.SPECS, 'anonymous operation')
            out, roles, _ = lang.SPECS[op]
            require(out == kind, 'anonymous operand type', 'types')
            fields = roles.split()
            require(set(value) == {'op', *fields}, 'anonymous operation fields ' + op)
            return self.operation(None, op, [value[k] for k in fields], path, depth + 1)
        return value

    def operation(self, name, op, args, path, depth=0):
        kind, fields, types = lang.SPECS[op]
        if self.mode != 'G0':
            args = [self.argument(x, want, f'{path}.{role}', depth)
                    for x, want, role in zip(args, types, fields.split(), strict=True)]
        self.trace['at'] = path
        result = self.append(op, args, path, name)
        if name is not None and kind == 'n':
            self.numbers.add(name)
        return result


def compile_g(mode, text, t, dims, trace=None):
    """Static compiler. Runtime numeric checks run on every concrete edit in F2."""
    if trace is None:
        trace = {}
    trace.update(parsed=False, bound=False, expanded=False, inline=0, nested=0,
                 commands=0, bytes=0, map=[], expressions=[], at='', reason='', stage='', limit='')
    try:
        require(mode in MODES, 'G mode')
        require(type(text) is str, 'G text')
        if len(text) > LIMIT or len(text.encode('utf8')) > LIMIT:
            trace['limit'] = 'source_bytes'
            raise Problem('syntax', 'response limit')
        source = lang.parse('F2', text)
        trace.update(parsed=True, source_commands=len(source))
        inputs = {**t['inputs'], **dims}
        expander = _Expand(mode, source, inputs, t['outputs'], trace)
        for i, (name, (op, *args)) in enumerate(source):
            expander.operation(name, op, args, f'$[{i}]')
        trace['at'] = ''
        rows = lang.bind(expander.rows, inputs, t['outputs'])
        trace['bound'] = True
        rendered = lang.emit('F2', rows)
        trace['bytes'] = len(rendered.encode())
        if trace['bytes'] > LIMIT:
            trace['limit'] = 'expanded_bytes'
            raise Problem('expansion', 'expanded G exceeds 24576 bytes')
        require(lang.parse('F2', rendered) == rows, 'F2 round trip')
        # Back-propagate output names along checked, strictly ordered dependencies.
        reaches = {key: {key} for key in t['outputs']}
        for row in reversed(trace['map']):
            targets = reaches.get(row['id'], set())
            row['outputs'] = sorted(targets)
            for key in row['refs']:
                reaches.setdefault(key, set()).update(targets)
        trace.update(expanded=True, stage='ok')
        return rows
    except Problem as exc:
        if str(exc) == 'expected 1..64 commands':
            trace['limit'] = 'source_commands'
        clean = str(exc).encode('utf8', errors='backslashreplace').decode()
        trace.update(stage=exc.stage, reason=clean)
        if clean != str(exc):
            raise Problem(exc.stage, clean) from None
        raise
    except (UnicodeError, RecursionError, OverflowError) as exc:
        trace.update(stage='syntax', reason=type(exc).__name__)
        raise Problem('syntax', trace['reason']) from None
