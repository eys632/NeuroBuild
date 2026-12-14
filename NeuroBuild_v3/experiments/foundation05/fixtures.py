"""Human calibration data for the independent checks only. Never sent to the model."""
import core  # Selects the pinned foundation04 modules.
import reference


def rows(case):
    """Create a fresh operation list with dimensions bound only through input IDs."""
    origin = [0, 0, 0]
    z = [0, 0, 1]
    if case in ('lean', 'ratio'):
        setup = [['shift', ['/', '@h', 2]]] if case == 'ratio' else []
        dx = '@shift' if case == 'ratio' else 300
        return setup + [
            ['base', ['rect', origin, '@w', 240]],
            ['o', ['extrude', '@base', [dx, 0, '@h']]],
        ]
    if case == 'ring':
        return [
            ['gap', ['-', '@R', '@r']],
            ['minimum', ['>=', '@gap', 75]],
            ['outer', ['circle', origin, z, '@R']],
            ['stock', ['extrude', '@outer', [0, 0, 320]]],
            ['inner', ['circle', [0, 0, -1], z, '@r']],
            ['tool', ['extrude', '@inner', [0, 0, 322]]],
            ['o', ['cut', '@stock', '@tool']],
        ]
    if case == 'pair':
        return [
            ['right', ['+', '@w', 120]],
            ['span', ['+', '@w', 240]],
            ['base', ['rect', origin, 120, 250]],
            ['o', ['extrude', '@base', [0, 0, '@h']]],
            ['j', ['translate', '@o', ['@right', 0, 0]]],
            ['top', ['rect', [0, 0, '@h'], '@span', 250]],
            ['k', ['extrude', '@top', [0, 0, 150]]],
        ]
    if case == 'turn':
        return [
            ['disc', ['circle', [500, 400, 0], z, 80]],
            ['o', ['extrude', '@disc', [0, 0, 300]]],
            ['blade', ['rect', [500, 350, 300], '@L', 100]],
            ['arm', ['extrude', '@blade', [0, 0, 70]]],
            ['j', ['rotate', '@arm', [500, 400, 0], z, '@angle']],
        ]
    if case == 'boss':
        return [
            ['base', ['rect', [-500, -400, 0], 1000, 800]],
            ['slab', ['extrude', '@base', [0, 0, 100]]],
            ['disc', ['circle', [0, 0, 100], z, '@R']],
            ['post', ['extrude', '@disc', [0, 0, '@h']]],
            ['stock', ['union', '@slab', '@post']],
            ['length', ['+', '@h', 102]],
            ['inner', ['circle', [0, 0, -1], z, 65]],
            ['tool', ['extrude', '@inner', [0, 0, '@length']]],
            ['o', ['cut', '@stock', '@tool']],
        ]
    return reference.rows(case)


def negative():
    cases = reference.negative()
    tilt = rows('ratio')
    dict(tilt)['o'][2][0] = 300
    strict = rows('ring')
    dict(strict)['minimum'][0] = '>'
    axis = rows('turn')
    dict(axis)['j'][2] = [0, 0, 0]
    missing = rows('pair')
    dict(missing)['j'][1] = '@absent'
    cases.update({
        'tilt_fixed': ('ratio', tilt),
        'ring_strict': ('ring', strict),
        'wrong_axis': ('turn', axis),
        'missing_link': ('pair', missing),
    })
    return cases
