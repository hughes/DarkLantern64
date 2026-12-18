"""Vigil, a continuous 30-second patrol clock and eleven camera shots."""
import math


FPS = 30
OPEN_AT = 798
# The first three cameras follow the actual northbound patrol. Eye and
# focus Z values are offsets from the watchman for those shots only.
SHOTS = (
    ("Bearer",48,
     (-3.36,1.56,-2.26), (-3.60,1.14,-2.10), (-2.33,.96,.42), (-2.33,.96,.42)),
    ("Penumbra",48,
     (-5.22,2.79,-.52), (-4.93,3.16,1.00), (-2.48,.58,1.18), (-2.48,.58,1.18)),
    ("Visor",48,
     (-1.12,1.15,-1.48), (-1.65,1.36,-1.38), (-2.01,1.23,0), (-2.02,1.28,0)),
    ("Awakening",96,
     (1.86,1.24,8.37), (-.91,2.42,5.78), (.24,2.72,-2.41), (-.20,2.95,-3.48)),
    ("Orrery",96,
     (-1.73,1.33,.25), (.99,2.48,.65), (-.09,1.76,-1.20), (.06,1.98,-1.20)),
    ("Gilded pages",96,
     (-4.08,1.75,1.37), (-4.93,1.08,.14), (-6.64,1.22,-.21), (-6.33,1.10,-.26)),
    ("Garnet",72,
     (7.32,5.24,-4.72), (5.50,4.87,-5.17), (6.50,4.89,-6.77), (6.41,4.68,-6.59)),
    ("Silver dust",96,
     (3.02,1.53,1.55), (1.64,3.35,-1.29), (-1.10,2.60,-2.24), (-1.40,4.40,-4.46)),
    ("The rose",96,
     (1.36,5.09,-4.12), (-1.03,7.12,-5.47), (.24,6.86,-9.12), (-.17,7.68,-9.12)),
    ("Rekindling",72,
     (-1.87,3.45,2.84), (.42,2.33,4.97), (-.35,2.49,-2.11), (.03,2.51,-2.79)),
    ("Beyond the seal",132,
     (.77,2.46,-5.26), (-.05,1.93,-9.90), (.02,2.27,-9.06), (0,2.45,-12.79)),
)


def _levels(frame):
    # The sun wakes first, followed by matching pairs along the nave.
    # Leave the moon alone at the rose. Light the gate last.
    def steps(start):
        return max(0,min(4,1+(frame-start)//7))

    wave = (0,48,36,31,10,18,27,44,10,18,27,44)
    lamps = [steps(165+delay)-steps(519+48-delay)+steps(698+delay) for delay in wave]
    lamps[1] -= steps(360)-steps(396)
    return lamps


def vigil_views(stride=1):
    """Subsample the same two-tick timeline for both preview and final capture."""
    if type(stride) is not int or stride < 1:
        raise ValueError("Expected a positive integer frame stride")
    views = []
    for shot,(name,count,start,end,look,finish) in enumerate(SHOTS):
        previous = None
        cut = len(views)
        for i in range(count):
            frame = len(views)
            t = (i+.5)/count
            u = .34*t+.66*t*t*(3-2*t)
            if shot<3:
                u = t
            if name=="Beyond the seal":
                move = max(0,(frame+.5-OPEN_AT)/(cut+count-OPEN_AT))
                u = .14*t+.86*move*move*(3-2*move)
            eye = [a+(b-a)*u for a,b in zip(start,end)]
            target = [a+(b-a)*u for a,b in zip(look,finish)]
            if shot<3:
                z = 2.45-1.16*frame/FPS
                eye[2] += z
                target[2] += z
            if name=="Orrery":
                eye[2] += .46*math.sin(math.pi*u)
            x,y,z = (a-b for a,b in zip(target,eye))
            yaw = math.degrees(math.atan2(x,z))
            if previous is not None:
                yaw = previous+math.remainder(yaw-previous,360)
            previous = yaw
            views.append(dict(id=f"vigil-{frame:04d}",shot=name,animation_time=frame/FPS,
                              position=[eye[0],eye[1]-1.5,eye[2]],yaw=yaw,
                              pitch=math.degrees(math.atan2(y,math.hypot(x,z))),
                              levels=_levels(frame),door_open=frame>=OPEN_AT,
                              detail=True,probes=True,escort=None))
    return views[::stride]
