"""Afterglow. A single 24-second camera and lighting timeline for paired captures."""
import math

if __package__:
    from .meridian_scene import WATCH_SPEED
else:
    from meridian_scene import WATCH_SPEED


FPS = 30
# Each cut starts a new shot. Positions are Y-up world-space eyes and targets.
SHOTS = (
    ("Lustre", 84,
     (1.49,1.19,.24), (-.46,2.04,.79), (.05,1.80,-1.2), (-.07,1.96,-1.2)),
    # Bearer eye and focus Z are offsets from the northbound watchman.
    ("Bearer", 72,
     (-1.28,.86,-2.01), (-2.98,1.25,-2.13), (-1.93,.87,0), (-1.97,.91,0)),
    ("Wicks", 84,
     (-4.93,1.24,-.32), (-4.24,1.62,1.11), (-6.42,1.14,-.30), (-6.58,1.26,-.22)),
    ("Eclipse", 102,
     (-.35,1.67,4.46), (-1.74,1.22,2.18), (.06,2.32,-2.24), (.03,2.08,-1.52)),
    ("Silver", 114,
     (2.76,2.12,1.49), (1.19,3.46,-1.65), (-2.57,2.44,-1.94), (-1.01,5.13,-5.54)),
    ("Glass", 90,
     (1.62,6.05,-4.34), (-.86,5.42,-3.68), (.23,7.40,-9), (-.12,7.09,-9)),
    ("Kindle", 90,
     (-.73,1.51,-3.46), (1.62,2.09,-2.42), (-.10,1.83,-1.2), (.08,1.95,-1.2)),
    ("Gilt", 84,
     (-1.46,1.49,-5.62), (.26,1.44,-3.19), (-2.21,2.33,-7.44), (-.05,4.02,-8.77)),
)

# First dimming step and first returning step in the level's lamp order.
# The desk flames go first. The last source to fade, the sun, returns first.
# The watchman's swinging lantern and moonlight continue through the dark.
CUES = (
    (304,556), (190,593), (224,615), (248,621),
    (209,611), (197,603), (218,584), (271,638),
    (232,609), (241,595), (259,573), (278,644),
)


def _level(frame, down, up):
    def steps(start):
        return max(0,min(4,1+(frame-start)//8))
    return 4-steps(down)+steps(up)


def afterglow_views(stride=1):
    """Subsample the same two-ticks-per-frame timeline for sparse boards."""
    if type(stride) is not int or stride < 1:
        raise ValueError("Expected a positive integer frame stride")
    views = []
    for name,count,start,end,look,finish in SHOTS:
        previous = None
        for i in range(count):
            frame = len(views)
            t = (i+.5)/count
            # Track the real northbound patrol leg at walking speed.
            u = t if name=="Bearer" else .30*t+.70*t*t*(3-2*t)
            eye = [a+(b-a)*u for a,b in zip(start,end)]
            target = [a+(b-a)*u for a,b in zip(look,finish)]
            if name=="Bearer":
                z = 2.45-WATCH_SPEED*frame/FPS
                eye[2] += z
                target[2] += z
            if name in ("Lustre","Kindle"):
                # Arc around the wheel instead of cutting across its rim.
                eye[2] += (.36 if name=="Lustre" else -.42)*math.sin(math.pi*u)
            x,y,z = (a-p for a,p in zip(target,eye))
            yaw = math.degrees(math.atan2(x,z))
            if previous is not None:
                yaw = previous+math.remainder(yaw-previous,360)
            previous = yaw
            views.append(dict(id=f"afterglow-{frame:04d}",shot=name,animation_time=frame/FPS,
                              position=[eye[0],eye[1]-1.5,eye[2]],yaw=yaw,
                              pitch=math.degrees(math.atan2(y,math.hypot(x,z))),
                              levels=[_level(frame,*cue) for cue in CUES],
                              detail=True,probes=True,door_open=False,escort=None))
    return views[::stride]
