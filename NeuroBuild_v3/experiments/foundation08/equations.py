"""R1. Compile one or two affine equalities to the unchanged R0 arithmetic tree."""
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'foundation06'))
from interface import Problem, calculate, lang, parse_expr, require


R1_PROMPT = """편집 가능한 설계의 치수 관계만 등식으로 작성한다. 바뀔 수 있는 원래 입력은 이름 그대로 쓰고 고정량은 숫자를 쓴다. 길이는 mm, 각도는 도다.
요청한 중간 치수를 미지수로 두고 미지수 수만큼의 등식 문자열을 담은 JSON 배열 하나만 출력해라. 등식마다 양변 사이에 = 하나를 쓴다. 프로그램이 입력 변경 때마다 연립해서 풀므로 양변에 미지수가 있어도 된다. 직접 정리한 등식도 허용한다. 입력이 정해지면 미지수에 대한 일차식이고 해가 유일해야 한다. 미지수끼리의 곱, 미지수가 든 분모나 함수 인수 금지.
양변은 공개 입력 이름, 미지수 이름, 십진수, + - * /, 괄호, sin 또는 cos만 사용한다. 함수의 인수는 도 단위다. 단위·설명 금지. 기호 곱셈은 *로 쓴다. 각 변은 200자, 16연산 이내다.
독립적인 표기 예시. 입력 t의 세 배를 q로 답하면 ["q=t*3"]이다. 예시의 이름이나 값을 복사하지 마라."""


def _op(op, x, y):
    # Reduce identities introduced during elimination only. In particular do
    # not turn 0 / x or x * 0 into a constant hiding an undefined expression.
    if op == '-' and y == 0:
        return x
    if op == '-' and x == 0 and type(y) in (int, float):
        return -y
    if op == '*' and x == 1:
        return y
    if op in ('*', '/') and y == 1:
        return x
    return (op, x, y)


def _affine(expr, unknowns):
    """Sparse coefficient map. None is the offset. Keep even cancelled symbols."""
    if type(expr) is not tuple:
        return {expr: 1} if expr in unknowns else {None: expr}
    op, a, *rest = expr
    x = _affine(a, unknowns)
    xs = x.keys() - {None}
    if op in ('sin', 'cos'):
        require(not xs, 'unknown inside trig', 'types')
        return {None: expr}
    y = _affine(rest[0], unknowns)
    ys = y.keys() - {None}
    if not xs and not ys:
        return {None: expr}
    if op in ('+', '-'):
        out = x.copy()
        for key, term in y.items():
            if op == '+' and key not in out:
                out[key] = term
            else:
                out[key] = _op(op, out.get(key, 0), term)
        return out
    if op == '/':
        require(not ys, 'unknown in denominator', 'types')
        return {k: _op('/', term, y[None]) for k, term in x.items()}
    require(not (xs and ys), 'product of unknown terms', 'types')
    if ys:
        return {k: _op('*', x[None], term) for k, term in y.items()}
    return {k: _op('*', term, y[None]) for k, term in x.items()}


def _row(raw, names, unknowns):
    require(type(raw) is str and raw.count('=') == 1, 'one equality required')
    lhs, rhs = [parse_expr(part, names) for part in raw.split('=')]
    x, y = _affine(lhs, unknowns), _affine(rhs, unknowns)
    xs, ys = x.keys() - {None}, y.keys() - {None}
    # Orient an equation with unknowns solely on its right the same way as
    # its mirror. A direct assignment retains its exact original R0 tree.
    direct = (lhs in unknowns and not ys) or (rhs in unknowns and not xs)
    if not xs and ys:
        x, y = y, x
    return dict(left=lhs, right=rhs, direct=direct, both_sides=bool(xs and ys),
                symbols=[k[1:] for k in unknowns if k in xs or k in ys],
                coefficients=[_op('-', x.get(k, 0), y.get(k, 0)) for k in unknowns],
                target=_op('-', y.get(None, 0), x.get(None, 0)))


def _solve(rows, dims):
    # Independent rows also cover every direct R0 formula without computing
    # a determinant or introducing avoidable multiplications in F2.
    if all(len(row['symbols']) == 1 for row in rows):
        per = {row['symbols'][0]: row for row in rows}
        if len(per) == len(dims):
            return {k: _op('/', per[k]['target'], per[k]['coefficients'][i])
                    for i, k in enumerate(dims)}
    require(len(rows) == 2, 'no unique solution', 'range')
    (a, b), (c, d) = [r['coefficients'] for r in rows]
    x, y = [r['target'] for r in rows]

    def det(a, b, c, d):
        return _op('-', _op('*', a, d), _op('*', b, c))

    denom = det(a, b, c, d)
    return {dims[0]: _op('/', det(x, b, y, d), denom),
            dims[1]: _op('/', det(a, x, c, y), denom)}


def _size(x):
    return 1 + sum(_size(arg) for arg in x[1:]) if type(x) is tuple else 0


def _tree(x):
    # A saved JSON trace can be rechecked without relying on tuple encoding.
    if type(x) is list:
        return tuple(_tree(arg) for arg in x)
    return x


def _condition(matrix):
    if len(matrix) == 1:
        strength = abs(matrix[0][0])
        rcond = 1.0 if strength else 0.0
    else:
        (a, b), (c, d) = matrix
        norm = max(abs(a) + abs(b), abs(c) + abs(d))
        adj = max(abs(d) + abs(b), abs(c) + abs(a))
        strength = abs(a*d - b*c)/adj if adj else 0.0
        rcond = strength/norm if norm else 0.0
    require(strength > 0, 'no unique solution', 'range')
    require(strength >= 1e-9 and rcond >= 1e-8, 'ill-conditioned system', 'range')
    return dict(strength=strength, rcond=rcond)


def check_r1(trees, trace, p):
    """At each edit, reject singularity and re-substitute into the original sides."""
    require(set(p) == set(trace['inputs']) and set(trees) == set(trace['dims']),
            'R1 parameter mismatch', 'types')
    require(all(type(v) in (float, int) and abs(v) <= 1e6 and math.isfinite(v)
                for v in p.values()), 'invalid public value', 'range')

    def value(node, params):
        return calculate({'x': _tree(node)}, params)['x']

    try:
        rows = trace['rows']
        matrix = [[value(c, p) for c in row['coefficients']] for row in rows]
        evidence = _condition(matrix)
        values = {k: value(v, p) for k, v in trees.items()}
        both = {**p, **values}
        checks = []
        for row in rows:
            x, y = value(row['left'], both), value(row['right'], both)
            tol = 1e-7 + 1e-10*max(abs(x), abs(y))
            require(abs(x - y) <= tol, 'substitution residual', 'range')
            checks.append(dict(lhs=x, rhs=y, residual=x-y, tolerance=tol))
        return values, dict(**evidence, matrix=matrix, checks=checks)
    except ArithmeticError as exc:
        raise Problem('range', 'R1 arithmetic ' + str(exc)) from None


def compile_r1(text, t, dims):
    """Return arithmetic trees accepted by interface.compose and a JSON trace."""
    inputs = t['inputs']
    require(1 <= len(dims) <= 2 and not set(inputs).intersection(dims),
            'one or two distinct unknowns', 'types')
    names = [*inputs, *dims]
    require(all(type(k) is str and re.fullmatch(lang.ID, k) for k in names),
            'invalid identifier', 'types')
    require(type(text) is str and len(text) <= 4096, 'R1 array size')
    try:
        items = json.loads(text, object_pairs_hook=lang.unique)
    except (ValueError, OverflowError, RecursionError):
        raise Problem('syntax', 'R1 array') from None
    require(type(items) is list and len(items) == len(dims), 'one equation per unknown')
    unknowns = ['@' + k for k in dims]
    rows = [_row(s, names, unknowns) for s in items]
    direct = all(r['direct'] for r in rows)
    coupled = any(len(r['symbols']) > 1 for r in rows)
    trace = dict(inputs=list(inputs), dims=list(dims), equations=items, rows=rows,
                 direct=direct, coupled=coupled, both_sides=any(r['both_sides'] for r in rows),
                 kind='direct' if direct else 'coupled' if coupled else 'implicit')
    try:
        trees = _solve(rows, list(dims))
        trace['operations'] = sum(_size(tree) for tree in trees.values())
        require(trace['operations'] <= 64, 'R1 expanded command limit', 'expansion')
        values, diagnostic = check_r1(trees, trace, inputs)
        trace['initial'] = dict(values=values, **diagnostic)
        return trees, trace
    except Problem as exc:
        exc.trace = trace
        raise
