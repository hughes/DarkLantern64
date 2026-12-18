"""Two matched leaves cut from the north wall and a walkable lamp vestibule.

Construction coordinates follow the Blender master, with height along Z.
"""
from math import cos, sin, tau


PANELS = ("rose-00", "rose-01", "rose-10", "rose-11")
JAMB = 1.17
FLOOR = .54
HANDLE = 1.73
CROWN = ((JAMB,2.22), (1.10,2.70), (.84,3.20), (.46,3.59), (0,3.80))
PENDANT = (0,10.65,2.52)


def split(scene, patch, transform):
    """Interpolate the original panel UVs across the fixed stone and oak."""
    name = patch.name
    sign = -1 if name.startswith("rose-0") else 1
    (left,y,lo), _, (right,_,hi), _ = patch.corners
    width,height = patch.size
    scene.materials[name]["double_sided"] = True
    leaf = "leaf-"+name
    hinge = sign*JAMB
    # The primary mesh uses the handle origin for the interaction ray.
    # The renderer automatically hinges it on its local minimum X.
    origin = 0 if name=="rose-00" else hinge

    def fan(mesh, outline):
        for a,b in zip(outline[1:],outline[2:]):
            points = []
            for x,z in (outline[0],a,b) if sign>0 else (outline[0],b,a):
                x *= sign
                u = (x-left)/(right-left)*(1-1/width)
                v = 1/height+(z-lo)/(hi-lo)*(1-1/height)
                scene.uv[mesh].append((round(u,8),round(v,8)))
                points.append((x,y,z) if mesh==name else (x-origin,0,z-HANDLE))
            scene.tri(mesh,*points)

    edge = max(abs(left),abs(right))
    if name.endswith("0"):
        fan(name, ((JAMB,lo),(edge,lo),(edge,hi),(JAMB,hi)))
        fan(leaf, ((0,FLOOR),(JAMB,FLOOR),(JAMB,hi),(0,hi)))
    else:
        fan(name, ((edge,hi),(0,hi),*reversed(CROWN),(edge,lo)))
        fan(leaf, ((0,lo),*CROWN))

    mesh = dict(model="mesh-"+leaf,material="mat-"+name)
    position = (origin,y,HANDLE)
    if name=="rose-00":
        # One proxy and one use event for the pair, including the upper tiles.
        top = CROWN[-1][1]
        box = dict(shape="box", center=[0,(FLOOR+top)/2-HANDLE,0],
                   half_size=[JAMB,(top-FLOOR)/2,.065])
        scene.leaves[leaf] = [dict(id="north-gate",kind="door",**mesh,transform=transform(position),
                                   collider=box,interaction_radius=1.55)]
    else:
        scene.leaves[leaf] = [
            dict(id=f"gate-{state}-{name}",kind="static",**mesh,transform=transform(position,yaw))
            for state,yaw in (("closed",0),("open",-90*sign))]


def _walls(scene, depth, roof):
    # Bound the doorway with upright boxes. Narrowing courses follow the
    # pointed arch above eye height, keeping both sight and light rays local.
    scene.collider("arch-north",(0,9.14,(11.8+roof)/2),(15.7,.28,11.8-roof))
    for sign in (-1,1):
        for i,(half,lo,hi) in enumerate(((JAMB,0,roof),(1.10,2.70,roof),(.84,3.20,roof),(.46,3.59,roof))):
            scene.collider(f"gate-jamb-{sign}-{i}",(sign*(7.85+half)/2,9.14,(lo+hi)/2),
                           (7.85-half,.28,hi-lo))
        # The leaves fold into shallow wall recesses beyond the walking lane.
        scene.collider(f"vestibule-side-{sign}",(sign*(JAMB+.1),9+depth/2,(FLOOR+roof)/2),
                       (.2,depth,roof-FLOOR))
    scene.collider("vestibule-end",(0,9+depth+.1,(FLOOR+roof)/2),(2*JAMB,.2,roof-FLOOR))
    scene.collider("vestibule-floor",(0,9+depth/2,FLOOR/2),(2*JAMB,depth,FLOOR))
    scene.collider("vestibule-vault",(0,9+depth/2,roof+.1),(2*JAMB,depth,.2))


def _window(scene, w, end, roof):
    # A miniature of the chamber rose above the brass floor star.
    mid = 2.34
    half = w*2.76/3.12
    for name,lo,hi in (("arch-dark",FLOOR,mid-half-.045),("arch-gold",mid-half-.045,mid-half),
                       ("arch-gold",mid+half,mid+half+.045),("arch-dark",mid+half+.045,roof)):
        scene.quad(name,(-w,end,lo),(w,end,lo),(w,end,hi),(-w,end,hi))
    for i,x in enumerate((-w,0)):
        for j,z in enumerate((mid-half,mid)):
            name = f"rose-{i}{j+2}"
            scene.quad(name,(x,end,z),(x+w,end,z),(x+w,end,z+half),(x,end,z+half))
            scene.uv[name].extend(scene.uv[name][:6])


def _pendant(scene,roof):
    x,y,z = PENDANT
    scene.quad("arch-rail",(-.016,y,z+.22),(.016,y,z+.22),(.016,y,roof),(-.016,y,roof))
    # Sample the luminous blue glass of the rose on the cut crystal.
    ring = [(x+.18*cos(i*tau/4),y+.18*sin(i*tau/4),z) for i in range(4)]
    for i,a in enumerate(ring):
        b = ring[(i+1)%4]
        scene.tri("arch-gold",a,b,(x,y,z+.24))
        scene.tri("rose-02",b,a,(x,y,z-.21))
        scene.uv["rose-02"].extend(((.66,.83),(.88,.74),(.92,.92)))


def vestibule(scene):
    # Recess walls beyond the open leaves, inside the 35 mm bake offset.
    w,end,roof = JAMB+.01,12.70,CROWN[-1][1]
    _walls(scene,end-9,roof)
    _window(scene,w,end,roof)
    _pendant(scene,roof)
    scene.quad("arch-lapis",(-w,9,roof),(-w,end,roof),(w,end,roof),(w,9,roof))
    depths = (9,10.24,11.82,end)
    for a,b in zip(depths,depths[1:]):
        scene.quad("arch-slate",(-w,a,FLOOR),(w,a,FLOOR),(w,b,FLOOR),(-w,b,FLOOR))
        for x in (-w,w):
            p,q = (a,b) if x<0 else (b,a)
            for name,lo,hi in (("arch-dark",FLOOR,1.20),("arch-gold",1.20,1.245),("arch-plaster",1.245,roof)):
                if name=="arch-plaster" and a>=10.24:
                    # Inset sun and crescent reliefs reuse the upper archive
                    # carvings without consuming another material or triangle.
                    name = "archive-11" if x<0 else "archive-21"
                    def uv(y,v):
                        u = .47+.48*(y-10.24)/(end-10.24)
                        return (round(u,6),v)
                    scene.uv[name].extend((uv(p,.04),uv(q,.04),uv(q,.74),uv(p,.04),uv(q,.74),uv(p,.74)))
                scene.quad(name,(x,p,lo),(x,q,lo),(x,q,hi),(x,p,hi))
    star = []
    for i in range(16):
        r = (.85,.24,.58,.24)[i%4]
        star.append((r*cos(i*tau/16),10.98+r*sin(i*tau/16),FLOOR+.011))
    for i,p in enumerate(star):
        scene.tri("arch-gold" if i%2 else "arch-trim",(0,10.98,FLOOR+.018),star[i-1],p)
