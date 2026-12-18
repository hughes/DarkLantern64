"""Two close passes around the Meridian armillary for paired brass captures."""
import math


FPS = 30
SUN = (0,1.88,-1.2)
# Shot, frames, first and last azimuth, first and last elevation in degrees.
# The front arc rises above the engraving. The reverse arc descends towards
# the clock, exposing the cool bevels as the central flame subsides.
PASSES = (
    ("Engraving",168,43,-61,-19,19),
    ("Reverse",144,124,207,17,-16),
)


def brass_views(stride=1):
    """Keep the same two simulation ticks per frame at every sampling stride."""
    if type(stride) is not int or stride < 1:
        raise ValueError("Expected a positive integer frame stride")
    views = []
    frame = 0
    for name,count,az0,az1,el0,el1 in PASSES:
        for i in range(count):
            if frame%stride == 0:
                t = (i+.5)/count
                u = .36*t+.64*t*t*(3-2*t)
                azimuth = az0+(az1-az0)*u
                elevation = el0+(el1-el0)*u
                a,e = math.radians(azimuth),math.radians(elevation)
                # A small push in at broadside keeps the outer rim inside
                # the 165-pixel-high viewport at both ends of each tilt.
                radius = 2.34-.15*math.sin(math.pi*u)
                horizontal = radius*math.cos(e)
                position = [SUN[0]+horizontal*math.sin(a),
                            SUN[1]+radius*math.sin(e)-1.5,
                            SUN[2]+horizontal*math.cos(a)]
                # Align all quarter steps to the twelve-frame preview boards.
                dim = sum(down<=frame<up for down,up in ((180,288),(192,276),(204,264),(216,252)))
                views.append(dict(id=f"brass-{frame:04d}",shot=name,animation_time=frame/FPS,
                                  position=position,yaw=azimuth-180,pitch=-elevation,
                                  levels=[4-dim]+[4]*11,detail=True,probes=True,
                                  door_open=False,escort=None))
            frame += 1
    return views
