"""South narthex. The closed portal and the Guild's lunar clock."""
from math import cos, pi, sin, tau
from random import Random

import bpy
from atelier import Batch, Vector, X, Y, Z, collection, light, material
import stonework as s


WALL = -11.5
CENTER = Vector((0, WALL, 7.03))
RIGHT = -X  # The viewer looks south. Positive Y comes out of the dial.


def _portal(coll):
    # Reuse the north gate's mesh data, with independent hinge transforms.
    # Only the roots are moved. The joinery beneath each pivot stays local.
    source = bpy.data.collections["05 | Meridian gate"]
    linked = {obj: obj.copy() for obj in source.objects}
    for original, obj in linked.items():
        obj.name = "Narthex | " + original.name
        coll.objects.link(obj)
        if original.parent:
            obj.parent = linked[original.parent]
        else:
            x, y, z = original.location
            obj.location = (-x*1.05, WALL+.043+9-y, (z-.54)*1.074+.007)
            obj.rotation_euler.z += pi
            obj.scale = (1.05, 1, 1.074)

    b = Batch()
    for x in (-2.90, 2.90):
        c = Vector((x, WALL+.234, 0))
        b.box(c + Z*3.21 - .108*Y, (.64, .27, 6.42), s.stone[2])
        b.box(c + Z*.43, (.814, .523, .86), s.dark)
        b.box(c + Z*.92, (.845, .581, .147), s.trim)
        for dx in (-.199, 0, .199):
            foot = c+dx*X+Y*(.128 if not dx else .057)
            b.lathe(foot, [(.93, .15), (1.13, .155), (1.21, .122), (1.28, .102),
                           (5.984, .098), (6.04, .126), (6.13, .123), (6.28, .177)],
                    s.dark if dx else s.lightstone, 12)
            for z in (1.17, 4.32, 4.62, 6.095):
                b.ring(foot+z*Z, .137 if z < 2 else .121, .019, s.gold, n=16)
        for z, w, h, m in ((6.245, .765, .092, s.trim), (6.334, .833, .101, s.dark),
                            (6.394, .878, .037, s.gold), (6.45, .926, .09, s.trim)):
            b.box(c+Z*z, (w, .625, h), m)
    s.arch(b, (0, WALL+.193, 0), X, 2.87, 6.48, 9.84, .318, .386, nseg=20)
    for z, height, depth, mat in ((4.337, .084, .346, s.trim), (4.437, .116, .407, s.dark),
                                 (4.511, .032, .475, s.gold), (4.565, .076, .504, s.lightstone)):
        b.box((0, WALL+depth/2, z), (5.32, depth, height), mat)
    for i in range(-11, 12):
        b.star((i*.216, WALL+.408, 4.435), .053, s.gold, RIGHT, Z, n=4, depth=.018)
    b.finish(coll, "South | Engaged shafts and clock hood", .004, origin=(0, WALL, 0))


def _axis(angle):
    """Clockwise radial vector, measured from twelve."""
    return RIGHT*sin(angle)+Z*cos(angle)


def _case(coll, blue):
    b = Batch()
    # Turn the mouldings around the clock arbor. All depths are measured
    # from the existing wall. The midnight-blue dial is solid enamel.
    b.rod(CENTER, CENTER+.235*Y, 2.309, s.border, 128)
    b.rod(CENTER+.231*Y, CENTER+.286*Y, 2.123, s.dark, 128)
    b.rod(CENTER+.284*Y, CENTER+.31*Y, 1.531, blue, 128)
    for r, d, profile, mat in (
            (2.321, .243, .056, s.trim), (2.261, .284, .026, s.bronze),
            (2.111, .309, .043, s.gold), (2.046, .311, .034, s.bronze),
            (1.983, .296, .014, s.gold), (1.658, .302, .017, s.gold),
            (1.52, .331, .027, s.gold), (1.47, .322, .012, s.bronze),
            (1.044, .333, .022, s.gold), (.97, .328, .009, s.gold)):
        b.ring(CENTER+d*Y, r, profile, mat, Y, 128, 10)
    for i in range(48):
        a = i*tau/48
        b.solid([CENTER+_axis(a+t)*r+.226*Y for t, r in
                 ((-.063, 2.099), (-.063, 2.254), (.063, 2.254), (.063, 2.099))],
                .053*Y, s.stone[(i*5) % 6])
        b.star(CENTER+2.19*_axis(a)+.28*Y, .064, s.gold if i % 4 == 0 else s.bronze,
               _axis(a+pi/2), _axis(a), n=4, inner=.54, depth=.047)
    b.finish(coll, "Lunar clock | Limestone and turned bronze", origin=CENTER)


def _hours(coll, gilt):
    b = Batch()
    # Cut the Roman hours from narrow bars so the file needs no fonts.
    for hour, numeral in enumerate(("XII", "I", "II", "III", "IV", "V", "VI",
                                     "VII", "VIII", "IX", "X", "XI")):
        angle = hour*tau/12
        up, across = _axis(angle), _axis(angle+pi/2)
        widths = [(.068 if ch == "I" else .15) for ch in numeral]
        offset = -.5*sum(widths)
        for ch, width in zip(numeral, widths):
            origin = CENTER+up*1.816+across*(offset+.5*width)+.295*Y
            offset += width
            strokes = {"I": [(0, 0)], "V": [(0, -.061), (0, .061)],
                       "X": [(-.064, .064), (.064, -.064)]}
            for lo, hi in strokes[ch]:
                bottom, top = origin-.113*up+lo*across, origin+.113*up+hi*across
                b.solid([bottom-.014*across, bottom+.014*across, top+.014*across, top-.014*across],
                        .023*Y, gilt)
                for p in (bottom, top):
                    b.rod(p-.029*across+.012*Y, p+.029*across+.012*Y, .009, gilt, 6)
        for j in range(5):
            a = angle+j*tau/60
            start, end = (1.558, 1.635) if j == 0 else (1.56, 1.604)
            b.rod(CENTER+start*_axis(a)+.304*Y, CENTER+end*_axis(a)+.304*Y,
                  .016 if not j else .009, s.gold, 8)
    b.finish(coll, "Lunar clock | Roman hours and minute track", origin=CENTER)


def _moons(coll, gilt):
    b = Batch()
    for i in range(8):
        a = tau*i/8
        c = CENTER+1.261*_axis(a)
        b.rod(c+.302*Y, c+.34*Y, .153, s.border, 40)
        b.ring(c+.349*Y, .163, .014, s.gold, Y, 40)
        # Project the terminator of a sphere onto the flat enamel ground.
        # Full moon at noon, new moon at six. All eight share a vertical axis.
        if i != 4:
            side = -1 if i < 4 else 1
            arc = [pi*(j/24-.5) for j in range(1, 24)]
            rim = [c+.35*Y+.14*(Z*sin(t)+RIGHT*side*cos(t)) for t in arc]
            line = [c+.35*Y+.14*(Z*sin(t)-RIGHT*side*cos(t)*cos(a)) for t in arc]
            b.solid([c+.35*Y-.14*Z]+rim+[c+.35*Y+.14*Z]+line[::-1], .009*Y, gilt)
        for j in range(1, 4):
            t = a+j*tau/32
            b.star(CENTER+1.261*_axis(t)+.31*Y, .064 if j == 2 else .03,
                   s.gold, RIGHT, Z, n=4, depth=.018)
    b.finish(coll, "Lunar clock | Eight moon phases", origin=CENTER)


def _sky(coll, gilt):
    b = Batch()
    # A small star chart with an offset ecliptic and two linked asterisms.
    rng = Random(319)
    for _ in range(72):
        r, a = rng.uniform(.25, .93), rng.random()*tau
        b.star(CENTER+r*_axis(a)+.311*Y, rng.uniform(.009, .023), gilt, RIGHT, Z, n=4, depth=.008)
    for group in (((-.846, .14), (-.69, .248), (-.512, .213), (-.426, .095), (-.192, .142),
                   (-.244, .362), (-.442, .319), (-.426, .095)),
                  ((.168, -.421), (.303, -.546), (.439, -.297), (.674, -.406), (.742, -.209))):
        points = [CENTER+RIGHT*x+Z*z+.326*Y for x, z in group]
        for p, q in zip(points, points[1:]):
            b.rod(p, q, .008, s.gold, 6)
        for p in points[:-1] if group[3] == group[-1] else points:
            b.star(p+.004*Y, .047, gilt, RIGHT, Z, n=4, depth=.017)
    b.ring(CENTER+.362*Y+RIGHT*.211+Z*.176, .66, .016, s.bronze, Y, 80)
    for sign in (-1, 1):
        a, v = _axis(sign*.55), _axis(sign*.55+pi/2)
        b.path([CENTER+Y*(.369+.018*sign)+.904*cos(t*tau/80)*a+.317*sin(t*tau/80)*v
                for t in range(80)], .01, s.gold, Y, 6, True)
    b.finish(coll, "Lunar clock | Ecliptic and star chart", origin=CENTER)


def _hands(coll, gilt):
    for name, length, angle, depth in (("Hours", 1.04, -1.02, .424), ("Minutes", 1.593, .941, .478)):
        b = Batch()
        axis, across = _axis(angle), _axis(angle+pi/2)
        p = CENTER+depth*Y
        def at(x, t):
            return p+across*x+axis*(length*t)
        b.solid([at(u, v) for u, v in ((-.035, -.29), (-.063, .06), (-.027, .61),
                                       (-.097, .758), (0, 1), (.097, .758), (.027, .61),
                                       (.063, .06), (.035, -.29))], .031*Y, gilt)
        b.ring(at(0, -.275), .097, .021, s.gold, Y, 24)
        b.rod(at(0, .758)+Y*.029, at(0, .758)+Y*.039, .044, s.red, 8)
        b.finish(coll, "Lunar clock | "+name, .004, origin=p)
    b = Batch()
    b.rod(CENTER+.31*Y, CENTER+.535*Y, .147, s.bronze, 32)
    b.star(CENTER+.524*Y, .252, s.gold, RIGHT, Z, n=12, inner=.52, depth=.069)
    b.rod(CENTER+.528*Y, CENTER+.598*Y, .109, gilt, 24, .084)
    b.rod(CENTER+.598*Y, CENTER+.62*Y, .061, s.red, 16, .043)
    b.finish(coll, "Lunar clock | Sun boss", origin=CENTER)


def _sconces(coll):
    flame = material("Narthex | Lamp wicks", (1, .348, .061), emission=21)
    b = Batch()
    for sign in (-1, 1):
        for x, z, reach, watts in ((2.307, 2.264, .77, 56), (2.895, 6.843, .914, 68)):
            p = Vector((sign*x, WALL+reach, z))
            b.box((sign*x, WALL+.08, z-.38), (.208, .212, .627), s.bronze)
            b.rod(p-reach*Y-.225*Z, p-.225*Z, .046, s.bronze)
            b.rod(p-reach*Y-.655*Z, p-.083*Y-.225*Z, .024, s.gold)
            b.lathe(p, [(-.414, .01), (-.356, .052), (-.314, .043), (-.288, .083),
                        (-.212, .073), (-.19, .125), (-.101, .245), (-.072, .247)], s.bronze, 12)
            for h, r in ((-.324, .054), (-.19, .132), (-.094, .255)):
                b.ring(p+h*Z, r, .014, s.gold, n=12)
            for i in range(5):
                d = X*cos(tau*i/5)+Y*sin(tau*i/5)
                b.lathe(p+.106*d, [(-.086, .046), (.025, .051), (.098, .027),
                                   (.142+.036*sin(i*4), .002)], flame, 8)
            light(coll, "South | Oil lamp", p+.089*Z, watts, (1, .352, .092), .146)
    b.finish(coll, "South | Corbel lamps", origin=CENTER)
    light(coll, "South | Indirect skylight", (1.18, -7.52, 7.41), 96, (.26, .463, 1), 3.87,
          "AREA", (0, WALL, 5.72))


def build():
    """Add after stonework.shell() and gate.build()."""
    coll = collection("15 | South narthex and lunar clock")
    blue = material("Narthex | Midnight enamel", (.018, .049, .094), .32, .25, .065)
    gilt = material("Narthex | Pale gold inlay", (.916, .616, .229), .34, .59, .074)
    _portal(coll)
    _case(coll, blue)
    _hours(coll, gilt)
    _moons(coll, gilt)
    _sky(coll, gilt)
    _hands(coll, gilt)
    _sconces(coll)
    return coll
