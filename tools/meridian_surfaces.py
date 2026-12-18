"""World-space receiver patches shared by Blender and the level exporter (Z up)."""
from dataclasses import dataclass
from math import dist


def _lantern(i):
    return [f"Lantern {i:02d} | amber", f"Lantern {i:02d} | chased cage"]


def _votives(suffix):
    return ["Votives | floor pool"+suffix, "Votives | pier foot"+suffix]


# In the same order as the warm gameplay lights in Scene.lighting(). The
# sconces and the small votives follow their nearest practical fixture.
CHAMBER_GROUPS = {
    "Sun": ["Lamp | heart of the armillary", "Lamp | amber solar glass"],
    "Desk": ["Chart-maker | candlelight", "Chart-maker | three flames"],
    "Surveyor": ["Surveyor's lamp | wick", "Surveyor's lamp | loose prop"],
    "Gallery": _lantern(12)+_lantern(13)+["The pole | wicks","The pole | votive glow"],
    "WestEntry": _lantern(1)+_lantern(9)+["South | Oil lamp","South | Oil lamp.001","South | West corbels"],
    "WestNave": _lantern(2)+_votives(""),
    "WestPier": _lantern(3)+_votives(".001"),
    "WestGate": ["Candle pool 01","Seven lights 01","North | reflected gold"],
    "EastEntry": _lantern(5)+_lantern(11)+["South | Oil lamp.002","South | Oil lamp.003","South | East corbels"],
    "EastNave": _lantern(6)+_lantern(14)+_votives(".002"),
    "EastPier": _lantern(7)+_votives(".003"),
    "EastGate": ["Candle pool 02","Seven lights 02","North | reflected gold.001"],
}


@dataclass(frozen=True)
class Patch:
    name: str
    corners: tuple
    size: tuple

    @property
    def extent(self):
        a, b, _, d = self.corners
        w, h = self.size
        # Adjacent images share their edge texel centres at the geometry seam.
        return dist(a, b)*w/(w-1), dist(a, d)*h/(h-1)


def _grid(name, point, xs, ys, size):
    for i, (x, u) in enumerate(zip(xs, xs[1:])):
        for j, (y, v) in enumerate(zip(ys, ys[1:])):
            yield Patch(f"{name}-{i}{j}", (point(x,y), point(u,y), point(u,v), point(x,v)), size)


def receivers():
    # Local XY on each plane goes right and up for a camera inside the room.
    north = lambda x, h: (x, 9, h)
    yield from _grid("rose", north, [-3.12, 0, 3.12], [0, 2.22, 4.52, 7.28, 10.04, 11.4], (64,32))
    for label, xs in (("left", [-7.85,-3.12]), ("right", [3.12,7.85])):
        yield from _grid(label, north, xs, [0, 5.4, 11.4], (32,64))
    yield from _grid("nave", lambda x,y: (x,y,0), [-7.85,-2.6,2.6,7.85],
                     [-11.5,-6.4,-1.88,3.12,9], (64,32))
    for label, sign in (("archive",-1), ("charts",1)):
        yield from _grid(label, lambda x,h: (7.85*sign,-1.25-sign*x,h),
                         [-10.25,-3,3,10.25], [0,4.4,8.25], (64,32))
    yield from _grid("clock", lambda x,h: (-x,-11.5,h), [-7.85,-2.95,2.95,7.85], [0,11.4], (32,64))
    yield Patch("landing", ((-3.06,7.02,.54),(3.06,7.02,.54),
                            (3.06,9,.54),(-3.06,9,.54)),(64,32))


def transport_receivers():
    yield from receivers()
    corners = ((-4.25,-3.55,0),(-4.25,-2.45,0),(-4.25,-2.45,5.17),(-4.25,-3.55,5.17))
    for name in ("pier","pier-shade"):
        yield Patch(name,corners,(32,64))
