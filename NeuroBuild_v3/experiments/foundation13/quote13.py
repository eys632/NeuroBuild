"""Secondary diagnosis only. Insert two ASCII quotes around one complete bare offset."""
import json

import paths13
from axis10 import Problem, shapes
from input13 import NAMES, aligns, bases
from quote12b import (_DECODER, _LITERAL, _Reject, _WS, _check, _quoted, _scalar)


def _boundaries(text):
    """Require a flat, complete object and both already-quoted labels in any order."""
    pos = 0
    seen = set()

    def space():
        nonlocal pos
        while pos < len(text) and text[pos] in _WS:
            pos += 1

    def take(ch):
        nonlocal pos
        space()
        _check(text.startswith(ch, pos), 'separator')
        pos += 1
        space()

    for index in range(3):
        take('{' if not index else ',')
        _check(text.startswith('"', pos), 'key')
        key, pos = _DECODER.raw_decode(text, pos)
        _check(key in ('base', 'align', 'offset') and key not in seen, 'unknown_or_duplicate_key')
        seen.add(key)
        take(':')
        if key != 'offset':
            _check(text.startswith('"', pos), 'unquoted_label')
            _, pos = _DECODER.raw_decode(text, pos)
            continue
        start = pos
        while pos < len(text) and text[pos] not in ',}':
            _check(text[pos] not in '"\\{[]:', 'mixed_value')
            pos += 1
        token = text[start:pos].rstrip(_WS)
        _check(token, 'missing_value')
        _check(not _LITERAL.fullmatch(token), 'malformed_number')
        end = start + len(token)
    take('}')
    _check(pos == len(text), 'extra_text')
    return [len(text[:i].encode('utf-8')) for i in (start, end)]


def transform(text: str, arm: str) -> dict:
    """Offsets are UTF-8 byte positions in the original. Never evaluate a repaired scalar."""
    if type(text) is not str or arm not in ('A', 'B', 'C', 'D'):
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
            return dict(body=text, insertions=[], status='unchanged', reason='valid_json')
        offsets = _boundaries(text)
        body = _quoted(raw, offsets)
        obj = _DECODER.decode(body)
        _check(obj['base'] in bases(arm) and obj['align'] in aligns(arm), 'invalid_label')
        _scalar(obj['offset'], NAMES)
        return dict(body=body, insertions=offsets, status='quoted', reason='whole_scalar')
    except _Reject as exc:
        reason = str(exc)
    except Problem:
        reason = 'restricted_scalar'
    except (ValueError, RecursionError, OverflowError):
        reason = 'malformed_or_oversized'
    return dict(body=text, insertions=[], status='rejected', reason=reason)
