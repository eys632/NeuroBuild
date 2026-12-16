"""Quote whole bare scalar expressions only. No input values, evaluator or task metadata."""
import json
import math
import re

import paths12b
from axis10 import ALIGN, Problem, number, shapes

_FIELDS = {'base', 'align', 'offset', 'size'}
_ANCHORS = ('world.zero', 'frame.min', 'frame.center', 'frame.max')
_WS = ' \t\n\r'
_JSON_NUMBER = re.compile(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?')
_LITERAL = re.compile(r'[+-]?\s*(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?')


class _Reject(ValueError):
    pass


def _check(ok, reason):
    if not ok:
        raise _Reject(reason)


def _unique(pairs):
    obj = dict(pairs)
    _check(len(obj) == len(pairs), 'duplicate_key')
    return obj


def _finite(token):
    value = float(token)
    _check(math.isfinite(value), 'nonfinite')
    return value


_DECODER = json.JSONDecoder(object_pairs_hook=_unique, parse_float=_finite, parse_constant=_finite)


def _scalar(value, names):
    """Use the frozen scalar parser; never evaluate even a constant expression."""
    if type(value) in (int, float):
        number(value)
        return
    _check(type(value) is str and 0 < len(value) <= 200, 'scalar_type_or_length')
    # A simple @reference bypasses expression parsing in _Expand and normally
    # gets bound by the enclosing program. There is no such program here.
    compiler = shapes._Expand('G2', [value], names, [], dict(inline=0, expressions=[], map=[]))
    ref = compiler.scalar(value, 'scalar')
    if not compiler.rows and isinstance(ref, str):
        _check(ref[1:] in names, 'unknown_reference')


def _scan(text, arm):
    """Read a flat object. Quoted parts use JSON escaping; nested values are never scalars."""
    pos = 0
    seen, boundaries = set(), []

    def space():
        nonlocal pos
        while pos < len(text) and text[pos] in _WS:
            pos += 1

    def take(ch):
        nonlocal pos
        space()
        _check(text.startswith(ch, pos), 'separator')
        pos += 1

    for index in range(4):
        take('{' if not index else ',')
        space()
        _check(text.startswith('"', pos), 'key')
        key, pos = _DECODER.raw_decode(text, pos)
        _check(key in _FIELDS and key not in seen, 'unknown_or_duplicate_key')
        seen.add(key)
        take(':')
        space()
        if text.startswith('"', pos):
            _, pos = _DECODER.raw_decode(text, pos)
            continue
        _check(key != 'align' and not (arm == 'C' and key == 'base'), 'unquoted_label')
        start = pos
        # Commas and object terminators cannot occur in a legal bare formula.
        # A nested container, escape or embedded quote invalidates the whole edit.
        while pos < len(text) and text[pos] not in ',}':
            _check(text[pos] not in '"\\{[]:', 'mixed_value')
            pos += 1
        token = text[start:pos].rstrip(_WS)
        _check(token, 'missing_value')
        if not _JSON_NUMBER.fullmatch(token):
            _check(not _LITERAL.fullmatch(token), 'malformed_number')
            boundaries.extend((start, start+len(token)))
    take('}')
    space()
    _check(pos == len(text) and boundaries, 'extra_text_or_no_candidate')
    return [len(text[:i].encode('utf-8')) for i in boundaries]


def _quoted(raw, offsets):
    edited = bytearray(raw)
    for i in reversed(offsets):
        edited[i:i] = b'"'
    _check(len(edited) <= shapes.LIMIT, 'response_limit')
    restored = edited.copy()
    for j in reversed(range(len(offsets))):
        i = offsets[j] + j
        _check(restored[i] == 34, 'quote_position')
        del restored[i]
    _check(restored == raw, 'not_reversible')
    return edited.decode('utf-8')


def transform(text: str, arm: str, names: tuple[str, ...]) -> dict:
    """Positions are zero-based UTF-8 byte boundaries in the unmodified response."""
    if type(text) is not str or arm not in ('A', 'B', 'C'):
        raise ValueError('invalid transform arguments')
    try:
        _check(len(text) <= shapes.LIMIT, 'response_limit')
        raw = text.encode('utf-8')
        _check(len(raw) <= shapes.LIMIT, 'response_limit')
        try:
            _DECODER.decode(text)
        except json.JSONDecodeError:
            pass
        else:
            # Preserve every syntactically complete JSON value, even a wrong schema.
            return dict(body=text, insertions=[], status='unchanged', reason='valid_json')
        offsets = _scan(text, arm)
        body = _quoted(raw, offsets)
        doc = _DECODER.decode(body)
        _check(set(doc) == _FIELDS and doc['align'] in ALIGN, 'schema_or_align')
        if arm == 'C':
            _check(doc['base'] in _ANCHORS, 'anchor')
        else:
            _scalar(doc['base'], names)
        for key in ('offset', 'size'):
            _scalar(doc[key], names)
        return dict(body=body, insertions=offsets, status='quoted', reason='whole_scalar')
    except _Reject as exc:
        reason = str(exc)
    except Problem:
        reason = 'restricted_scalar'
    except (ValueError, RecursionError, OverflowError):
        reason = 'malformed_or_oversized'
    return dict(body=text, insertions=[], status='rejected', reason=reason)
