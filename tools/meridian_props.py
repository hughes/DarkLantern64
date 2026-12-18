"""Resident, low-poly Meridian furnishings. Coordinates are Blender metres, Z up."""
from math import cos, hypot, pi, sin, tau


def _offset(p, axis, distance):
    return tuple(a + distance*b for a, b in zip(p, axis))


def _cross(a, b):
    x, y, z = a
    u, v, w = b
    return y*w-z*v, z*u-x*w, x*v-y*u


def _unit(v):
    length = hypot(*v)
    return tuple(x / length for x in v)


def _radials(axis, count, phase=0):
    reference = (1, 0, 0) if abs(axis[0]) < .9 else (0, 1, 0)
    u = _unit(_cross(axis, reference))
    v = _cross(axis, u)
    for i in range(count):
        a = phase + tau*i/count
        yield tuple(x*cos(a) + y*sin(a) for x, y in zip(u, v))


def _strip(scene, mat, a, b):
    """Connect two counterclockwise profiles, allowing a pole at either end."""
    for i in range(len(a)):
        j = (i+1) % len(a)
        if a[i] == a[j]:
            scene.tri(mat, a[i], b[j], b[i])
        elif b[i] == b[j]:
            scene.tri(mat, a[i], a[j], b[i])
        else:
            scene.quad(mat, a[i], a[j], b[j], b[i])


def _turn(scene, x, y, levels, finishes, sides=4):
    rays = list(_radials((0, 0, 1), sides, pi/sides))
    rings = [[_offset((x, y, z), d, r) for d in rays] for z, r in levels]
    for mat, a, b in zip(finishes, rings[:-1], rings[1:], strict=True):
        _strip(scene, mat, a, b)
    return rings[-1]


def _bar(scene, mat, a, b, radius, sides=3, caps=False):
    axis = _unit(tuple(q-p for p, q in zip(a, b)))
    rays = list(_radials(axis, sides))
    bottom = [_offset(a, d, radius) for d in rays]
    top = [_offset(b, d, radius) for d in rays]
    _strip(scene, mat, bottom, top)
    if caps:
        for i in range(1, sides-1):
            scene.tri(mat, bottom[0], bottom[i+1], bottom[i])
            scene.tri(mat, top[0], top[i], top[i+1])


ARMILLARY_CENTER = (0, 1.2, 1.88)
# Axis, radius, section width and divisions. Also used by meridian_polish.
GIMBALS = (
    ((.259, -.966, 0), .83, .099, 18),
    ((.584, -.392, -.711), .682, .073, 14),
    ((-.619, -.546, -.563), .529, .056, 12),
)


def gimbal_profiles(center, normal, radius, width, sides):
    # A triangular section gives distinct highlights on both faces and
    # leaves a dark inner edge when the player moves around the instrument.
    axis = _unit(normal)
    rays = list(_radials(axis, sides))
    ridge, front, back = [
        [_offset(_offset(center, axis, d), u, r) for u in rays]
        for d, r in ((0, radius+width/2), (.39*width, radius-width/2), (-.39*width, radius-width/2))
    ]
    return axis, rays, ridge, front, back


def _gimbal(scene, m, center, normal, radius, width, sides, graduated=False):
    axis, rays, ridge, front, back = gimbal_profiles(center, normal, radius, width, sides)
    _strip(scene, m["gold"], ridge, front)
    _strip(scene, m["bronze"], front, back)
    _strip(scene, m["brass"], back, ridge)
    if graduated:
        for i in range(sides):
            # Raised hour indices sit on the nave-facing bevel.
            j = (i+1) % sides
            def mark(t, depth):
                a = tuple(p*(1-t)+q*t for p, q in zip(ridge[i], ridge[j]))
                b = tuple(p*(1-t)+q*t for p, q in zip(front[i], front[j]))
                return _offset(tuple(p*(1-depth)+q*depth for p, q in zip(a, b)), axis, .019)
            scene.tri(m["ink"], mark(.39, .08), mark(.61, .08), mark(.5, .89 if i % 3 == 0 else .57))
    return rays


def _armillary(scene, m):
    center = ARMILLARY_CENTER
    _turn(scene, 0, 1.2, [(0, .807), (.117, .807), (.117, .475), (.296, .353),
                         (.676, .353), (.758, .486), (.84, .486), (.974, .093), (1.1, 0)],
          [m[k] for k in ("verde", "brass", "bronze", "verde", "gold", "verde", "bronze", "gold")], 8)
    _gimbal(scene, m, center, *GIMBALS[0], graduated=True)
    _gimbal(scene, m, center, *GIMBALS[1])
    track = _gimbal(scene, m, center, *GIMBALS[2])
    for i in (1, 8):
        x, y, z = _offset(center, track[i], GIMBALS[2][1])
        _turn(scene, x, y, [(z-.113, 0), (z, .105), (z+.113, 0)], [m["ink"], m["lapis"]])
    _bar(scene, m["brass"], (0, 1.2, 1.057), (0, 1.2, 2.716), .027)
    _turn(scene, 0, 1.2, [(1.681, 0), (1.786, .176), (1.974, .176), (2.079, 0)],
          [m["amber"], m["fire"], m["amber"]], 8)
    for i in range(12):
        a = tau*i/12
        def ray(t, r):
            return r*cos(t), 1.2, 1.88+r*sin(t)
        scene.tri(m["foil"], ray(a-.21, .143), ray(a, .384 if i % 3 == 0 else .287), ray(a+.21, .143))
    # Keep the eye-level light and its sight lines above the solid plinth.
    scene.collider("prop-armillary", (0, 1.2, .484), (1.44, 1.44, .968))


def _lantern(scene, m, where, wall):
    x, y, z = where
    _turn(scene, x, y, [(z-.429, 0), (z-.197, .168), (z+.199, .19),
                         (z+.242, .247), (z+.509, 0)],
          [m["bronze"], m["amber"], m["gold"], m["brass"]])
    p = x, y, z+.465
    _bar(scene, m["bronze"], p, _offset(p, wall, .61), .046)
    for sx in (-1,1):
        for sy in (-1,1):
            a = x+sx*.126, y+sy*.126, z-.197
            b = x+sx*.141, y+sy*.141, z+.199
            scene.quad(m["foil"], _offset(a,(-sy,sx,0),.014),_offset(a,(sy,-sx,0),.014),
                       _offset(b,(sy,-sx,0),.014),_offset(b,(-sy,sx,0),.014))


def _portable(scene, m):
    x, y = 5.47, -6.68
    _turn(scene, x, y, [(.18, .157), (.27, .147), (.49, .134), (.532, .173), (.652, 0)],
          [m["bronze"], m["amber"], m["gold"], m["brass"]], 6)
    # The curved bail reads against the stair even below eye height.
    for i in range(6):
        def handle(a, r):
            return x+r*cos(a), y, .525+2*r*sin(a)
        a, b = pi*i/6, pi*(i+1)/6
        scene.quad(m["foil"], handle(a, .135), handle(b, .135), handle(b, .104), handle(a, .104))
    scene.collider("prop-surveyor", (x, y, .224), (.261, .261, .088))


def _candle(scene, m, x, y, z, height):
    _turn(scene, x, y, [(z, .072), (z+height, .056), (z+height+.133, 0)],
          [m["wax"], m["fire"]])


def _candelabrum(scene, m, side):
    x, y = 2.39*side, 7.44
    _turn(scene, x, y, [(.54, .347), (.854, .093), (1.798, .056), (2.197, .154), (2.275, 0)],
          [m["brass"], m["bronze"], m["brass"], m["gold"]])
    _candle(scene, m, x, y, 2.221, .368)
    for sign in (-1, 1):
        u = x+.372*sign
        _bar(scene, m["gold"], (x, y, 1.531), (u, y, 1.979), .056)
        _candle(scene, m, u, y, 1.948, .224+.034*sign)
    scene.collider("prop-candelabrum-" + ("east" if side > 0 else "west"),
                   (x, y, 1.315), (.466, .466, 1.55))


def _desk(scene, m):
    x = -6.31
    scene.box(m["oak"], (x, 0, .784), (.856, 2.152, .092))
    scene.box(m["bronze"], (x, 0, .252), (.118, 1.719, .098))
    for side in (-1, 1):
        scene.box(m["oak"], (x, .844*side, .372), (.671, .118, .744))
    scene.collider("prop-chart-desk", (x, 0, .415), (.856, 2.152, .83))
    # Reserve the centre of the desk for the mission pickup.
    scene.quad(m["wax"], (-6.584, -.973, .845), (-6.064, -.922, .845),
               (-6.101, -.424, .845), (-6.621, -.475, .845))
    for y in (-.922, -.484):
        _bar(scene, m["wax"], (x-.295, y-.026, .897), (x+.275, y+.026, .897), .067, 6, True)
    scene.tri(m["bronze"], (x-.178, -.848, .861), (x+.141, -.677, .861), (x-.096, -.579, .861))
    for dx, y, height in ((-.238, .792, .395), (.014, .877, .29), (-.05, .612, .184)):
        _candle(scene, m, x+dx, y, .83, height)


def build(scene):
    # Additive colors keep small polished edges legible in the dark room.
    # The level owns lamp intensities and gameplay visibility.
    finishes = {
        "verde": ((.165, .371, .276), (.018, .047, .043)),
        "bronze": ((.554, .263, .102), (.056, .021, .007)),
        "brass": ((.904, .523, .185), (.145, .066, .013)),
        "gold": ((1, .792, .36), (.304, .178, .046)),
        "ink": ((.067, .126, .195), (.009, .018, .028)),
        "amber": ((.687, .253, .045), (1, .424, .058)),
        "fire": ((.883, .642, .202), (1, .758, .291)),
        "oak": ((.424, .214, .112), (.019, .009, .003)),
        "wax": ((.976, .768, .498), (.098, .065, .036)),
    }
    m = {key: scene.mat("prop-"+key, rgb, glow)
         for key, (rgb, glow) in finishes.items()}
    m["lapis"] = "arch-lapis"  # Share blue stone to leave a material slot for the watchman.
    m["foil"] = "arch-rail"  # Thin, two-sided brass shared with the gallery.
    _armillary(scene, m)
    _desk(scene, m)
    _portable(scene, m)
    for sign in (-1, 1):
        _candelabrum(scene, m, sign)
        for y, z in ((-9, 2.84), (-3, 2.62)):
            _lantern(scene, m, (sign*3.14, y, z), (sign, 0, 0))
        _lantern(scene, m, (sign*4.25, 1.90, 2.68), (0, 1, 0))
    _lantern(scene, m, (7.32, 7.97, 5.12), (1, 0, 0))
    # A second verde antico plinth holds the gallery pickup.
    top = _turn(scene, 6.46, 6.45, [(3.6, .344), (4.312, .207), (4.46, .36)],
                [m["verde"], m["brass"]], 8)
    for i in range(1, len(top)-1):
        scene.tri(m["verde"], top[0], top[i], top[i+1])
    scene.collider("prop-gallery-plinth", (6.46, 6.45, 4.03), (.637, .637, .86))
    for y in (1.56, 4.51, 7.42):
        _turn(scene, 7.55, y, [(3.6, .149), (3.794, .085), (3.868, .143), (3.91, 0)],
              [m["bronze"], m["brass"], m["gold"]])
        _candle(scene, m, 7.55, y, 3.872, .238)
