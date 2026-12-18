"""Low-poly structure of the Meridian Chamber, in metres with Blender Z up."""
from math import cos, pi, sin, sqrt


PIERS = (-9, -3, 3, 9)
BAYS = (-6, 0, 6)
HALF = 4.25
WALL = 7.85
SPRING = 5.15
NAVE = 11.14
AISLE = 8.02
NAVE_CUTS = (0, .66, .91, 1)
AISLE_CUTS = (0, .66, 1)
DOWN = (0, 0, -1)


def _face(scene, mat, toward, a, b, c, d=None):
    """Keep the same visible side when reflecting a bay or reversing an arch."""
    x, y, z = (b[i] - a[i] for i in range(3))
    u, v, w = (c[i] - a[i] for i in range(3))
    nx, ny, nz = toward
    flip = (y*w-z*v)*nx + (z*u-x*w)*ny + (x*v-y*u)*nz < 0
    if d is None:
        if flip:
            b,c = c,b
        scene.tri(mat,a,b,c)
    elif flip:
        scene.quad(mat, a, d, c, b)
    else:
        scene.quad(mat, a, b, c, d)


def _curve(t, peak, spring=SPRING):
    return spring + (peak-spring)*sqrt((1-(.27+.73*t)**2)/.9271)


def _vault(scene, m, x, y, radius, peak, cuts):
    # Slice the two intersecting barrels at matching distances from the
    # crown. Both webs of every groin meet at the same diagonal vertices.
    mat = m["lapis"] if x == 0 else m["plaster"]
    for sx in (-1, 1):
        for sy in (-1, 1):
            def section(t):
                dx, dy = sx*radius, sy*3
                h = _curve(t,peak)
                return (x+dx*t,y+dy*t,h), (x+dx,y+dy*t,h), (x+dx*t,y+dy,h)
            for lo, hi in zip(cuts, cuts[1:]):
                a, b, c = section(lo)
                d, e, f = section(hi)
                if hi == 1:
                    _face(scene,mat,DOWN,a,b,d)
                    _face(scene,mat,DOWN,a,c,d)
                else:
                    _face(scene,mat,DOWN,a,b,e,d)
                    _face(scene,mat,DOWN,a,c,f,d)
                if x == 0:
                    def rib(p, sign):
                        return p[0]+sign*sx*.056, p[1]-sign*sy*.081, p[2]-.083
                    _face(scene,m["gold"],DOWN,rib(a,-1),rib(a,1),rib(d,1),rib(d,-1))
    if x == 0:
        # A hanging boss closes the four mitres at the crown.
        def rim(j):
            return .425*cos(j*pi/4), y+.425*sin(j*pi/4), peak-.044
        for j in range(8):
            scene.tri(m["gold" if j%2 else "dark"],rim(j+1),rim(j),(0,y,peak-.511))


def _arch(scene, m, x, y, radius, peak, cuts, *, undercroft=False):
    """A peaked transverse rib with two sloping faces, also used under the walk."""
    spring,depth = (2.08,.204) if undercroft else (SPRING,.235)
    for sign in (-1,1):
        for lo,hi in zip(cuts,cuts[1:]):
            def point(t, side):
                z = _curve(t,peak,spring)
                r = radius if side else radius-depth
                if not side:
                    z -= depth*1.6*(1-t)
                if undercroft:
                    return x+side*depth, y+sign*r*t, z
                return x+sign*r*t, y+side*depth, z
            for side in (-1,1):
                if y == 9 and side == 1:
                    continue
                mat = m["stone"] if side < 0 else m["trim"]
                _face(scene,mat,DOWN,point(lo,side),point(hi,side),point(hi,0),point(lo,0))
            if y == -9:
                # Close the south porch above the full outer curve.
                a,b = point(lo,-1),point(hi,-1)
                _face(scene,m["lapis"],(0,-1,0),a,b,(b[0],b[1],NAVE),
                      None if lo == 0 and peak == NAVE else (a[0],a[1],NAVE))


def _arcade(scene, m, sign, y):
    # Two concentric arches on each long wall. The blue spandrel bridges
    # the difference in height without a second shell above the aisle.
    toward = (-sign,0,0)
    x = sign*HALF
    for dy in (-1,1):
        def edge(t, peak, r=3, offset=0):
            return x+sign*offset,y+dy*r*t,_curve(t,peak)
        for peak,cuts in ((NAVE,NAVE_CUTS),(AISLE,AISLE_CUTS)):
            forward, rear = (-.26,0) if peak == NAVE else (0,.29)
            def profile(t):
                return (edge(t,peak,3,forward), edge(t,peak-.345,2.72,forward),
                        edge(t,peak-.345,2.72,rear) if peak == NAVE else edge(t,peak,3,rear))
            for lo,hi in zip(cuts,cuts[1:]):
                a,b,c = profile(lo)
                d,e,f = profile(hi)
                _face(scene,m["trim"],toward,a,d,e,b)
                _face(scene,m["gold"],DOWN,b,e,f,c)
        # Both curves share the first interval and the springing. The nave
        # has one additional cut on the steep section above the pier.
        a,b,c,d = [edge(t,NAVE) for t in NAVE_CUTS]
        e,f,_ = [edge(t,AISLE) for t in AISLE_CUTS]
        _face(scene,m["lapis"],toward,a,b,f,e)
        _face(scene,m["lapis"],toward,b,c,d,f)


def _piers(scene,m):
    for y in PIERS:
        for sign in (-1,1):
            x = sign*HALF
            # Alternating distances to the shaft give the eight facets the
            # silhouette of four clustered shafts under a flared capital.
            def ring(j, height, radius):
                r = .461 if j % 2 and height in (1.11,4.32) else radius
                return x+r*cos(j*pi/4), y+r*sin(j*pi/4), height
            profile = ((0,.837),(.867,.793),(1.11,.678),(4.32,.678),(5.17,.909))
            for j in range(8):
                if y == 9 and j < 4:
                    continue
                # Each quarter of a pier reuses the baked west mouldings.
                in_beam = x < 0 and y == -3 and j in (0,1,2,7)
                surface = "pier" if in_beam else "pier-shade"
                for low,high in zip(profile,profile[1:]):
                    scene.pier(surface,j,ring(j,*low),ring(j+1,*low),ring(j+1,*high),ring(j,*high))
                if sign > 0 and y > 0:
                    scene.tri(m["trim"],(x,y,5.17),ring(j,*profile[-1]),ring(j+1,*profile[-1]))
            scene.collider(f"arch-pier-{sign}-{y}",(x,y,2.56),(1.414,1.414,5.12))
            a, b = sign*(WALL-.415),sign*WALL
            path = [(b,y-.33),(a,y-.33),(a,y+.33),(b,y+.33)]
            for i,(p,q) in enumerate(zip(path,path[1:])):
                if y == 9 and i == 2:
                    continue
                normal = ((0,-1,0),(-sign,0,0),(0,1,0))[i]
                _face(scene,m["stone"],normal,(*p,0),(*q,0),(*q,SPRING),(*p,SPRING))
            scene.collider(f"arch-pilaster-{sign}-{y}",((a+b)/2,y,SPRING/2),(.415,.66,SPRING))


def _rail(scene,m,x,y0,z0,y1,z1,count):
    def p(i, height, offset=0):
        t = i/count
        return x+offset,y0+(y1-y0)*t,z0+(z1-z0)*t+height
    for i in range(count+1):
        w = .205 if i%4 == 0 else .096
        a,b = p(i,-.162),p(i,.836)
        scene.quad(m["baluster"],(x,a[1]-w/2,a[2]),(x,a[1]+w/2,a[2]),
                   (x,b[1]+w/2,b[2]),(x,b[1]-w/2,b[2]))
    scene.quad(m["rail"],p(0,.786,-.036),p(count,.786,-.036),
               p(count,.934,-.036),p(0,.934,-.036))
    scene.quad(m["rail"],p(0,.934,-.088),p(count,.934,-.088),
               p(count,.934,.088),p(0,.934,.088))


def _gallery(scene,m):
    # The tops of these solid boxes are also the player's support surfaces.
    # The 18 cm rise stays below the 28 cm step limit, even on the last tread.
    left = 4.98
    for i in range(20):
        y = -6.85+.32*i
        h = .18*(i+1)
        scene.quad(m["stone"],(left,y,h-.18),(WALL,y,h-.18),(WALL,y,h),(left,y,h))
        for start,end,mat in ((y,y+.056,"trim"),(y+.056,y+.32,"slate")):
            scene.quad(m[mat],(left,start,h),(WALL,start,h),(WALL,end,h),(left,end,h))
        scene.quad(m["dark"],(left,y,0),(left,y,h),(left,y+.32,h),(left,y+.32,0))
        scene.collider(f"arch-stair-{i}",((left+WALL)/2,y+.16,h/2),(WALL-left,.32,h))
    _rail(scene,m,5.12,-6.79,.183,-.45,3.69,16)
    for i in range(4):
        top = 1.78+.90*i
        scene.collider(f"arch-stair-rail-{i}",(5.12,-6.05+1.6*i,top/2),(.147,1.6,top))
    # The back of the stairs closes the south end of the undercroft.
    scene.quad(m["dark"],(left,-.45,0),(left,-.45,3.224),(WALL,-.45,3.224),(WALL,-.45,0))
    scene.quad(m["slate"],(4.43,-.45,3.6),(WALL,-.45,3.6),(WALL,9,3.6),(4.43,9,3.6))
    scene.quad(m["dark"],(4.43,-.45,3.224),(4.43,9,3.224),(WALL,9,3.224),(WALL,-.45,3.224))
    scene.quad(m["trim"],(4.43,-.45,3.224),(left,-.45,3.224),(left,-.45,3.6),(4.43,-.45,3.6))
    scene.collider("arch-gallery",(6.14,4.275,3.412),(3.42,9.45,.376))
    for lo,hi,mat in ((3.224,3.334,"dark"),(3.334,3.397,"gold"),(3.397,3.60,"trim")):
        scene.quad(m[mat],(4.43,-.45,lo),(4.43,-.45,hi),(4.43,9,hi),(4.43,9,lo))
    _rail(scene,m,4.61,-.4,3.60,2.62,3.60,7)
    _rail(scene,m,4.61,3.38,3.60,8.62,3.60,12)
    scene.collider("arch-gallery-rail",(4.61,4.275,4.055),(.168,9.45,.91))
    scene.box(m["trim"],(4.87,-.397,4.032),(.566,.131,.864))
    scene.collider("arch-return",(4.87,-.397,4.032),(.566,.131,.864))
    for i,y in enumerate((-.34,5.97)):
        for z,r,h,top,key in ((0,.445,.445,.324,"dark"),(.445,.324,1.537,.324,"stone"),
                              (1.982,.324,1.247,.469,"trim")):
            scene.cylinder(m[key],(4.62,y,z),r,h,sides=4,top=top,caps=False)
        scene.collider(f"arch-support-{i}",(4.62,y,1.61),(.717,.717,3.22))
    for y in (1.33,4.5,7.5):
        _arch(scene,m,4.69,y,1.48,3.224,AISLE_CUTS,undercroft=True)


def _landing(scene,m):
    for i in range(3):
        y = 6.12+.45*i
        w = 3.46-.20*i
        h = (i+1)*.18
        scene.quad(m["dark"],(-w,y,h-.18),(w,y,h-.18),(w,y,h-.046),(-w,y,h-.046))
        scene.quad(m["gold"],(-w,y,h-.046),(w,y,h-.046),(w,y,h),(-w,y,h))
        if i != 2:  # The top landing is a separate Cycles receiver.
            # Keep the exposed side ledges beside the next narrower step.
            # Two central samples catch the light through the open gate.
            edge = ((-w,y,h),(0,y,h),(w,y,h),(w,9,h),(-w,9,h))
            for j,p in enumerate(edge):
                scene.tri(m["stone"],(0,y+.10,h),edge[j-1],p)
        for side in (-1,1):
            x = side*w
            _face(scene,m["dark"],(side,0,0),(x,y,h-.18),(x,9,h-.18),(x,9,h),(x,y,h))
        scene.collider(f"arch-gate-step-{i}",(0,(y+9)/2,h-.09),(2*w,9-y,.18))


def build(scene):
    m = {}
    for name, gain in (("pier", .86), ("pier-shade", .48)):
        scene.mat(name,(.65,.65,.78),(gain,gain,gain))
        scene.materials[name]["texture"] = dict(uri=f"meridian/{name}.png",width=32,height=64,format="CI8")
    for name,color,glow in (
            ("stone",(.66,.55,.426),.028), ("trim",(.831,.719,.521),.049),
            ("dark",(.206,.287,.298),.021), ("gold",(.891,.599,.203),.139),
            ("lapis",(.145,.238,.478),.063), ("plaster",(.213,.358,.342),.043),
            ("slate",(.318,.35,.415),.021), ("baluster",(.697,.586,.43),.037),
            ("rail",(.947,.657,.265),.24)):
        m[name] = scene.mat("arch-"+name,color,tuple(c*glow for c in color),double=name in ("rail","baluster"))
    scene.collider("arch-floor",(0,-1.25,-.16),(2*WALL,20.5,.32))
    for sign in (-1,1):
        scene.collider(f"arch-wall-{sign}",(sign*(WALL+.14),-1.25,5.9),(.28,20.5,11.8))
    scene.collider("arch-south",(0,-11.64,5.9),(2*WALL,.28,11.8))
    # The north wall, lintel and door share the vestibule's opening dimensions.
    for y in BAYS:
        _vault(scene,m,0,y,HALF,NAVE,NAVE_CUTS)
        for sign in (-1,1):
            _vault(scene,m,sign*6.05,y,1.8,AISLE,AISLE_CUTS)
            _arcade(scene,m,sign,y)
    for y in PIERS:
        _arch(scene,m,0,y,HALF,NAVE,NAVE_CUTS)
        for sign in (-1,1):
            _arch(scene,m,sign*6.05,y,1.8,AISLE,AISLE_CUTS)
    scene.quad(m["lapis"],(-WALL,-11.5,NAVE),(-WALL,-9,NAVE),(WALL,-9,NAVE),(WALL,-11.5,NAVE))
    _piers(scene,m)
    _gallery(scene,m)
    _landing(scene,m)
