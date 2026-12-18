"""Procession, a 29-second silent camera tour of the Meridian Chamber."""
import math


FPS = 30
DESK = 1
OPEN_AT = 30  # Local to the final shot.
# Name, frames, eye endpoints and focus endpoints, in Y-up game metres.
# Each unique name marks a cut where the detail cache can be prewarmed.
SHOTS = (
    ("Hours", 72,
     (1.04,3.26,6.74), (-.36,4.57,7.37), (.27,6.59,11.5), (-.12,6.99,11.5)),
    ("Nave", 90,
     (-1.45,1.12,8.62), (.55,1.70,5.85), (.10,2.90,-2.65), (-.19,2.73,-3.28)),
    ("Compass", 78,
     (-1.42,5.40,1.30), (.78,4.34,1.70), (.03,.25,-1.25), (-.17,.48,-1.18)),
    ("Stone", 60,
     (-1.51,.85,4.08), (-1.96,1.73,2.10), (-3.71,1.13,3.03), (-3.68,2.24,3.03)),
    # The watchman walks south on the east leg of his patrol at 10 seconds.
    ("Watch", 78,
     (1.22,1.48,-.63), (2.79,.96,2.53), (2.03,.96,-2.85), (2.07,.94,.17)),
    ("Gold", 102,
     (-3.86,1.62,1.29), (-4.84,1.17,.43), (-6.65,1.34,-.09), (-6.41,1.14,-.37)),
    ("Charts", 72,
     (5.07,4.98,-1.27), (5.77,5.37,.43), (7.85,5.52,.03), (7.85,5.29,.04)),
    ("Motes", 90,
     (3.06,1.45,2.03), (1.91,2.33,.19), (-.72,2.56,-2.24), (-1.69,3.45,-3.44)),
    ("Rose", 96,
     (-1.56,4.62,-4.65), (.64,7.61,-5.70), (-.14,6.27,-9), (.12,7.93,-9)),
    ("Threshold", 132,
     (-.57,2.28,-5.25), (.02,1.76,-9.76), (0,2.31,-9), (0,2.31,-12.70)),
)


def _smooth(t):
    return t*t*(3-2*t)


def procession_views(stride=1):
    """Return the trial camera schema, with the world advancing two ticks per frame."""
    if type(stride) is not int or stride < 1:
        raise ValueError("Expected a positive integer frame stride")
    views = []
    for name, count, start, end, look, finish in SHOTS:
        previous = None
        for i in range(count):
            t = (i+.5)/count
            u = .35*t+.65*_smooth(t)
            levels = [4]*12
            gate = False
            if name == "Watch":
                u = t  # Match the guard's constant walking speed.
            elif name == "Gold":
                # A draught dips the candles beside the chalice, then subsides.
                levels[DESK] = 4-sum(lo <= i < hi for lo,hi in ((14,82),(24,72),(34,62)))
            elif name == "Threshold":
                # Hold back until the leaves part, then enter the vestibule.
                gate = i >= OPEN_AT
                approach = max(0, (i+.5-OPEN_AT)/(count-OPEN_AT))
                u = .14*t+.86*_smooth(approach)

            eye = [a+(b-a)*u for a,b in zip(start,end)]
            if name == "Compass":
                eye[2] += .42*math.sin(math.pi*u)
            x,y,z = (a+(b-a)*u-p for a,b,p in zip(look,finish,eye))
            yaw = math.degrees(math.atan2(x,z))
            if previous is not None:
                yaw = previous+math.remainder(yaw-previous,360)
            previous = yaw
            frame = len(views)
            views.append(dict(id=f"procession-{frame:04d}",shot=name,animation_time=frame/FPS,
                              position=[eye[0],eye[1]-1.5,eye[2]],yaw=yaw,
                              pitch=math.degrees(math.atan2(y,math.hypot(x,z))),
                              levels=levels,door_open=gate,detail=True,probes=True,escort=None))
    return views[::stride]
