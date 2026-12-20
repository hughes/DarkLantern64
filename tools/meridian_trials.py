"""A repeatable chamber walkthrough with cache turns and controlled comparisons."""
import math

if __package__:
    from .meridian_nocturne import nocturne_views
    from .meridian_scene import WATCH_SPEED
else:
    from meridian_nocturne import nocturne_views
    from meridian_scene import WATCH_SPEED


def trial_views(stride=1):
    frames = []
    # Revisit exactly the wide nave cameras and light transitions from Nocturne.
    for view in nocturne_views()[-105:]:
        frames.append(dict(view,door_open=False,detail=True,probes=True,escort=None))
    def add(name,eye,focus,levels,*,detail=True,probes=True,escort=None,gate=False):
        x,y,z = (a-b for a,b in zip(focus,eye))
        frames.append(dict(shot=name,position=[eye[0],eye[1]-1.5,eye[2]],
                    yaw=math.degrees(math.atan2(x,z)),pitch=math.degrees(math.atan2(y,math.hypot(x,z))),
                    door_open=gate,levels=list(levels),detail=detail,probes=probes,escort=escort))

    lit,dark = [4]*12,[0]*12
    for i in range(75):
        t = min(1,i/44)
        add("Clock",(.7-.7*t,2.1+2*t,6.9+1.3*t),(0,5.75,11.5),lit,detail=not 44<=i<60)
    for i in range(60):
        add("Gallery",(4.97+i*.012,5.12,-1.1+i*.026),(7.85,5.32,0),lit)
    for i in range(90):
        t = min(1,i/36)
        levels = lit.copy()
        levels[1] = max(0,min(4,(83-i)//5))
        add("Shelves",(-3.55-t,1.71,.3-.46*t),(-6.65,1.35,-.18),levels,detail=not 40<=i<56)
    # This shot poses the watchman on the archive aisle, off his normal patrol.
    # Keep the staged pass centered on the desk and moving at the same
    # speed as the gameplay stride driving the boots and lantern socket.
    for i in range(120):
        t = i/119
        add("Lantern",(-3.12,1.31,.80-.83*t),(-5.8,1.02,-1.1+1.5*t),dark,
            escort=[-5.40,0,-.255+WATCH_SPEED*(i-59.5)/30])
    for i in range(36):
        add("Return",(0,3.3,8.3),(0,5.55,11.5),lit)
    for i in range(132):
        t = min(1,max(0,(i-35)/96))
        t = t*t*(3-2*t)
        add("Threshold",(.46*(1-t),2.76-.72*t,-4.36-5.52*t),(.09,1.12+.88*t,-10.15-2.45*t),lit,gate=i>=24)
    for i in range(42):
        add("Seal",(-1.1,2.8,-4.18),(0,1.44,-8.55),lit,gate=i<21)
    for i,v in enumerate(frames):
        v.update(id=f"trial-{i:04d}",animation_time=i/30)
    return frames[::stride]
