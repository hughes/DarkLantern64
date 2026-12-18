"""Three vaulted bays, the arcades and a raised east walk."""
from random import Random
from atelier import *

BAYS=(-6,0,6)
PIERS=(-9,-3,3,9)
HALF=4.25
SIDE=7.85
SPRING=5.15
PEAK=11.14


def quarry():
    global stone, lightstone, base, trim, dark, gold, bronze, lapis, plaster, border, tile, timber, red
    stone=[material("Limestone | course %02d"%i,tuple(a*f for a in (.262,.225,.198)),.77,grain=.57)
           for i,f in enumerate((.74,.93,1.11,.82,1.0,1.21))]
    lightstone=material("Caen stone | relief",(.46,.382,.282),.65,grain=.46)
    base=material("Recesses | mortar",(.094,.083,.073),.86,grain=.5)
    trim=material("Honed taupe | carved profiles",(.34,.289,.236),.54,grain=.4)
    dark=material("Polished serpentine",(.048,.083,.084),.32,grain=.24,variation=.78)
    gold=material("Burnished gold leaf",(.81,.448,.121),.31,.78,.17,variation=.26)
    bronze=material("Oxidised bronze",(.175,.11,.044),.39,.76,.34,variation=.63)
    lapis=material("Vault | lapis fresco",(.052,.107,.179),.78,grain=.53,scale=.78)
    plaster=material("Aisle vault | terre verte",(.079,.133,.132),.78,grain=.45,scale=.7)
    border=material("Frieze | Nero portoro",(.044,.038,.039),.31,grain=.26)
    tile=[material("Wet slate | %02d"%i,tuple(a*f for a in (.106,.13,.144)),.32+.04*(i%3),
                   grain=.35,scale=1.62,variation=.68) for i,f in enumerate((.7,.8,1,1.07,1.3,.98))]
    timber=material("Smoked oak",(.077,.036,.018),.52,grain=.4)
    red=material("Porphyry",(.175,.052,.043),.32,grain=.34)


def masonry(b,center,axis,w,h,seed,step=.38):
    # The centre marks the bottom of the inner face. Masonry extends outward.
    rng=Random(seed)
    n=Z.cross(axis)
    origin=Vector(center)
    angle=atan2(axis.y,axis.x)
    b.box(origin-n*.29+Z*h/2,(w,.50,h),base,angle)
    rows=round(h/step)
    for j in range(rows):
        start=-w/2
        while start<w/2-.001:
            width=step*rng.uniform(1.6,3)
            if start==-w/2 and j%2:
                width*=.58
            if start+width>w/2-.30:
                width=w/2-start
            b.box(origin+axis*(start+.5*width)+Z*((j+.5)*h/rows)-n*rng.uniform(.093,.121),
                  (width-.011,.24,h/rows-.009),rng.choice(stone),angle)
            start+=width


def end_walls():
    walls=collection("01 | Ashlar and window reveal")
    b=Batch()
    # X runs to the west to give a south-facing normal.
    masonry(b,(0,9,0),-X,15.9,4.52,10)
    for s in [-1,1]:
        masonry(b,(s*5.355,9,4.52),-X,5.19,7.3,8+s)
    masonry(b,(0,9,10.04),-X,5.52,1.8,16)
    masonry(b,(0,-11.5,0),X,15.9,11.8,26)
    for s in [-1,1]:
        masonry(b,(s*SIDE,-1.25,0),s*Y,20.5,10.9,30+s)
    b.finish(walls,"Coursed wall stone",.012)
    b=Batch()
    # Continuous circular opening with NO backing geometry across the rose.
    def boundary(i,inner):
        a=tau*i/80
        rad=2.36 if inner else 2.76/max(abs(cos(a)),abs(sin(a)))
        return (rad*cos(a),9,7.28+rad*sin(a))
    for i in range(80):
        b.solid([boundary(i,True),boundary(i+1,True),boundary(i+1,False),boundary(i,False)],
                (0,.48,0),stone[(i//3)%6])
    b.finish(walls,"Oculus | rebated ashlar",.003)
    b=Batch()
    bands=[(.15,.30,.29,dark),(.33,.13,.21,trim),(.46,.09,.16,stone[1]),(1.08,.18,.12,dark),
           (1.215,.076,.17,trim),(1.266,.022,.165,bronze),(4.42,.13,.23,dark),(4.54,.076,.19,trim)]
    for z,h,d,m in bands:
        for s in [-1,1]:
            b.box((s*(SIDE-d/2),-1.25,z),(d,20.5,h),m)
            for direction in (-1,1):
                b.box((direction*4.94,9 if s==1 else -11.5,z),(5.92,d*1.8,h),m)
    b.finish(walls,"Continuous plinth and cornice",.007)


def curve(u):
    # Two-centred arch, with a vertical tangent at the springing.
    return sqrt(max(0,1.0-(.27+.73*abs(u))**2)/.9271)


def vault(coll, center, hx, hy, low, high, nave):
    # Four curved webs meet at the groins. Their parameterization shares the
    # exact coordinates of each diagonal rib, including the impost and crown.
    b=Batch()
    col=lapis if nave else plaster
    rows,cols=24,40
    def at(ax,by,u,v):
        return Vector(center)+ax*u+by*v+Z*(low+(high-low)*curve(v)+.12*(u*u-v*v))
    for ax,by in ((X*hx,Y*hy),(-X*hx,-Y*hy),(Y*hy,-X*hx),(-Y*hy,X*hx)):
        pts=[]
        for j in range(rows):
            u=1-(j/rows)**2
            for i in range(cols+1):
                pts.append(at(ax,by,u,u*sin(pi*(i/cols-.5))))
        pts.append(at(ax,by,0,0))
        faces=[]
        for j in range(rows-1):
            for i in range(cols):
                k=j*(cols+1)+i
                faces.append((k,k+1,k+cols+2,k+cols+1))
        for i in range(cols):
            k=(rows-1)*(cols+1)+i
            faces.append((k,k+1,len(pts)-1))
        b.add(pts,faces,col)
    obj=b.finish(coll,"Crown | blue plaster" if nave else "Aisle | green plaster",origin=center,normals=False)
    for poly in obj.data.polygons:
        poly.use_smooth=True
    b=Batch()
    factor=1 if nave else .64
    for sx in [-1,1]:
        for sy in [-1,1]:
            d=Vector((hx*sx,hy*sy,0))
            side=Z.cross(d).normalized()
            path=[Vector(center)+d*u+Z*(low+(high-low)*curve(u)) for u in [1-(i/36)**2 for i in range(37)]]
            for offset,drop,rad,m in [(0,.04,.157,trim),(0,.196,.068,lightstone),(0,.257,.019,gold),
                                      (-.16,.042,.039,bronze),(.16,.042,.039,bronze)]:
                b.path([p+factor*(offset*side-drop*Z) for p in path],factor*rad,m,side,10)
            for f in (.35,.65):
                u=1-f*f
                c=Vector(center)+d*u+Z*(low+(high-low)*curve(u)-factor*.245)
                b.lathe(c,[(-.065,.065),(-.018,.13),(.06,.12)],gold,8)
    for ax,by in ((X*hx,Y*hy),(-X*hx,-Y*hy),(Y*hy,-X*hx),(-Y*hy,X*hx)):
        b.path([at(ax,by,1-(i/24)**2,0)-.02*Z for i in range(25)],.055*factor,gold,by.normalized(),8)
        if nave:
            # Gilt stars follow the slope of the four individual plaster panels.
            for u in (.28,.44,.57,.69,.80,.89,.955):
                for v in (-.82,-.50,-.22,.22,.50,.82):
                    p=at(ax,by,u,u*v)
                    a=ax.normalized()
                    across=(at(ax,by,u,u*v+.001)-at(ax,by,u,u*v-.001)).normalized()
                    normal=a.cross(across)
                    b.star(p-normal*.045,.075 if abs(v)>.3 else .049,gold,a,-across,depth=.009)
    b.lathe(center,[(high+z*factor,r*factor) for z,r in
                    ((-.51,.082),(-.46,.20),(-.37,.24),(-.32,.42),(-.23,.47),(-.15,.39),(.02,.26))],
            bronze,16)
    for z,r in ((-.36,.27),(-.24,.47)):
        b.ring(Vector(center)+Z*(high+z*factor),r*factor,.037*factor,gold)
    b.finish(coll,"Vault | roll ribs and bosses",origin=center)


def arch(b,center,axis,r,low,high,thick,depth,stonework=True,nseg=12):
    # Radiating blocks and twin engaged rolls. The axis runs across the span.
    n=Z.cross(axis)
    mid=Vector(center)
    for sign in [-1,1]:
        def pt(t,offset,forward=0):
            u=1-t*t
            return mid+sign*axis*((r+offset)*u)+Z*(low+(high-low+offset)*curve(u))+forward*n
        for i in range(nseg):
            t=(i+.012)/nseg
            u=(i+.988)/nseg
            pts=[pt(t,0,-.5*depth),pt(u,0,-.5*depth),pt(u,thick,-.5*depth),pt(t,thick,-.5*depth)]
            b.solid(pts,depth*n,stone[(i+2)%6] if stonework else trim)
        for offset,forward,radius,m in [(-.075,0,.167,lightstone),(-.043,-.43,.108,trim),
                                       (-.043,.43,.108,trim),(.94,.51,.092,dark),(.94,-.51,.092,dark),
                                       (.13,.52,.044,bronze),(.13,-.52,.044,bronze),(-.25,0,.035,gold)]:
            b.path([pt(j/34,offset*thick,forward*depth) for j in range(35)],radius*thick,m,n,10)


def pillar(center,coll,idx):
    rng=Random(51+idx)
    x,y,z=center
    b=Batch()
    def turn(profile,m=trim,n=12):
        b.lathe(center,profile,m,n,pi/n)
    turn([(0,.862),(.16,.862),(.234,.78),(.254,.78),(.32,.715)],stone[1],8)
    turn([(.305,.759),(.39,.759),(.412,.707),(.78,.707),(.84,.75),(.93,.72)],dark,8)
    turn([(.915,.735),(1,.735),(1.06,.655),(1.12,.655),(1.22,.553)],trim)
    for j in range(7):
        bottom=1.18+.47*j
        turn([(bottom,.508),(bottom+.465,.508)],rng.choice(stone))
    for i in range(8):
        a=i*pi/4
        d=Vector((cos(a),sin(a),0))
        c=Vector(center)+.503*d
        rr=.178 if i%2==0 else .132
        b.lathe(c,[(1.04,rr*1.34),(1.14,rr*1.34),(1.23,rr),(4.16,rr*.92),
                   (4.23,rr*1.13),(4.32,rr*1.1)],dark if i%2==0 else stone[3],14)
        for h in (1.25,1.34,4.08,4.18):
            b.ring(c+h*Z,rr,.019,gold if h!=1.34 else bronze,n=18)
    turn([(4.25,.657),(4.35,.657),(4.39,.686),(4.46,.686),(4.83,.84),(4.9,.836)],dark)
    turn([(4.86,.823),(4.94,.93),(5.05,.93),(5.105,.85),(5.2,.85)],trim,8)
    for h,r,s,m in ((.23,.77,.025,bronze),(.44,.696,.028,gold),(.78,.696,.022,gold),
                     (1.06,.684,.031,bronze),(4.34,.664,.042,bronze),(4.495,.704,.025,gold),
                     (4.87,.845,.039,gold),(5.06,.904,.029,bronze)):
        b.ring((x,y,h),r,s,m,n=40)
    for i in range(24):
        a=i*tau/24
        d=Vector((cos(a),sin(a),0))
        side=Z.cross(d)
        # Fold the stone leaves around a raised midrib.
        c=Vector(center)+d*.667+4.39*Z
        path=[c+d*(.27*t*t)+Z*(.44*t+.062*sin(pi*t)) for t in (0,.26,.57,.8,1)]
        pts=[]
        for q,v in zip(path,(.012,.059,.09,.072,.003)):
            pts.extend([q-side*v,q+d*.051,q+side*v])
        b.add(pts,[(i,i+1,i+4,i+3) for j in range(4) for i in (3*j,3*j+1)],
              lightstone if i%2 else trim)
        b.path([q+d*.053 for q in path],.011,gold,side,6)
    b.finish(coll,"Clustered pier %02d"%idx,origin=center)


def structure():
    vaults=collection("02 | Star vaults and limestone ribs")
    piers=collection("03 | Nave and engaged shafts")
    for i,y in enumerate(PIERS):
        b=Batch()
        arch(b,(0,y,0),X,HALF-.35,SPRING,PEAK-.41,.48,.61)
        for s in (-1,1):
            pillar((s*HALF,y,0),piers,2*i+(s==1)+1)
            b.box((s*7.72,y,2.65),(.54,.63,5.3),trim)
            b.box((s*7.72,y,5.15),(.72,.95,.48),lightstone)
            arch(b,(s*6.05,y,0),X,1.60,SPRING,7.76,.26,.52,nseg=10)
        b.finish(vaults,"Transverse arch %02d"%(i+1),.004,origin=(0,y,0))
    for y in BAYS:
        vault(vaults,(0,y,0),HALF,3,SPRING,PEAK,True)
        for s in (-1,1):
            b=Batch()
            arch(b,(s*HALF,y,0),Y,2.70,SPRING,PEAK-.40,.42,.59)
            # Deep blue upper spandrel shields the space above each aisle vault.
            for side in (-1,1):
                pts=[(s*4.49,y+side*3*(1-(j/32)**2),SPRING+2.77*curve(1-(j/32)**2))
                     for j in range(33)]
                b.solid(pts+[(s*4.49,y,11.46),(s*4.49,y+side*3,11.46)],s*.25*X,lapis)
            arch(b,(s*4.39,y,0),Y,2.78,SPRING,7.79,.28,.27,nseg=13)
            p=Vector((s*4.45,y,8.98))
            b.rod(p,p+s*.095*X,.88,dark,48)
            for r,m in ((.90,trim),(.83,gold),(.31,bronze),(.27,gold)):
                b.ring(p,r,.052 if m==trim else .024,m,X,48)
            for i in range(8):
                d=cos(i*pi/4)*Y+sin(i*pi/4)*Z
                b.ring(p+d*.554,.213,.024,lightstone,X,24)
                b.star(p+d*.554,.165,gold,Y,-s*Z,depth=.048)
            b.star(p,.279,gold,Y,-s*Z,depth=.10)
            b.finish(vaults,"High arcade",.003,origin=(s*HALF,y,0))
            vault(vaults,(s*6.05,y,0),1.80,3,SPRING,8.02,False)
    b=Batch()
    b.box((0,-10.3,11.0),(16.5,2.8,.50),lapis)
    b.box((0,0,11.52),(16.2,23,.30),base)
    b.finish(vaults,"Roof and south soffit")


def pavement():
    col=collection("04 | Flagstones and compass")
    b=Batch()
    rng=Random(11)
    b.box((0,-1.25,-.25),(16,20.6,.26),base)
    for j in range(25):
        y=9-(j+.5)*.84
        a=-7.94
        while a<7.86:
            w=rng.choice((.82,1.14,1.52)) if a>-7.94 or j%2 else .5
            b.box((a+w/2,y,-.083+rng.uniform(-.004,.004)),(w-.013,.828,.16),rng.choice(tile))
            a+=w
    b.finish(col,"Slate | staggered flags",.013)
    b=Batch()
    for side in (-1,1):
        for x,w,mat in [(3.4,.21,border),(3.25,.034,bronze),(3.54,.034,bronze)]:
            b.box((x*side,-1,.002),(w,20,.027),mat)
        for j in range(36):
            b.box((side*3.4,-10+j*.49,.017),(.11,.11,.01),gold,pi/4)
    p=Vector((0,1.2,0))
    def polar(r,a,h):
        return p+Vector((r*cos(a),r*sin(a),h))
    def band(r,t,h,m,n=96,alternate=None):
        for j in range(n):
            a0,a1=tau*j/n,tau*(j+1)/n
            b.solid([polar(r,a0,h),polar(t,a0,h),polar(t,a1,h),polar(r,a1,h)],-.034*Z,
                    m if j%2==0 or alternate is None else alternate)
    band(.30,3.14,.016,border)
    band(.75,2.09,.019,dark)
    band(2.1,2.54,.022,red)
    band(2.58,2.84,.021,dark)
    band(2.88,3.02,.023,trim,64,stone[4])
    for r,w in [(1.01,.026),(1.84,.019),(2.03,.018),(2.08,.018),
                (2.12,.022),(2.52,.023),(2.56,.03),(2.85,.02),(3.05,.022),(3.135,.014)]:
        band(r-w,r,.025,gold)
    for j in range(32):
        a=j*tau/32
        for k in (-1,1):
            b.solid([polar(2.14,a,.025),polar(2.321,a+k*.087,.025),polar(2.488,a,.025)],
                    -.014*Z,lightstone if k==1 else bronze)
        for i in range(4):
            r=2.57
            b.box(polar(r+.05,a+i*tau/128,.027),(.106 if i else .20,.019,.011),gold,a)
    for j in range(16):
        a=j*tau/16
        for k in (-1,1):
            b.solid([polar(.56,a,.032),polar(1.18,a+k*tau/32,.032),
                     polar(2.014 if j%2==0 else 1.61,a,.032)],-.015*Z,
                    lightstone if k==1 else bronze)
    b.finish(col,"Wind rose | porphyry, brass and stone",origin=p)


def baluster(b,x,y,z):
    b.lathe((x,y,z),[(0,.083),(.09,.088),(.14,.059),(.22,.043),(.30,.068),
                      (.37,.078),(.44,.058),(.65,.036),(.73,.07),(.78,.086)],trim,8)
    b.ring((x,y,z+.365),.079,.013,bronze,n=12,sides=6)


def rail(b,a,c):
    a,c=Vector(a),Vector(c)
    steps=round((c-a).length/.255)
    for k in range(steps):
        baluster(b,*(a+(c-a)*((k+.50)/steps)))
    for h,r,m in ((.8,.072,trim),(.898,.05,bronze),(.937,.018,gold),(.013,.098,dark)):
        b.rod(a+h*Z,c+h*Z,r,m,8)
    for pt in (a,c):
        b.lathe(pt,[(0,.14),(.10,.14),(.14,.105),(.78,.105),(.80,.15),(.94,.15),
                    (1.01,.08),(1.10,.115),(1.18,.047),(1.23,.01)],bronze,8)


def gallery():
    coll=collection("08 | East stair and gallery")
    b=Batch()
    # Three low, broad steps to the northern gate.
    for i in range(3):
        start=6.12+i*.45
        w=6.92-i*.40
        b.box((0,(9+start)/2,.09+i*.18),(w,9-start,.18),stone[i+2])
        b.box((0,start-.015,.148+i*.18),(w+.06,.105,.064),trim)
        b.box((0,start-.066,.102+i*.18),(w,.012,.012),bronze)
    for j in range(8):
        b.box(((j-3.5)*.754,8.015,.54),(.742,1.92,.035),tile[j%6])
    # Stair rises along the east aisle, visible behind the eastern piers.
    for i in range(20):
        y=-6.85+.32*i
        z=(i+1)*.18
        b.box((6.32,y+.16,z/2),(2.68,.32,z),stone[i%6])
        b.box((6.32,y+.041,z-.035),(2.69,.135,.068),trim)
        b.box((6.32,y-.02,z-.073),(2.675,.035,.017),bronze)
    b.box((6.17,4.275,3.412),(3.48,9.45,.376),tile[3])
    b.box((4.47,4.275,3.505),(.28,9.45,.16),trim)
    b.box((4.47,4.275,3.29),(.38,9.45,.13),dark)
    b.box((4.47,4.275,3.38),(.395,9.45,.028),bronze)
    b.finish(coll,"Landings and nosings",.008)
    b=Batch()
    for lo,hi in ((0,10),(10,20)):
        rail(b,(5.15,-6.75+.32*lo,.14+.18*lo),(5.15,-6.75+.32*hi,.14+.18*hi))
    rail(b,(4.61,-.34,3.61),(5.15,-.34,3.61))
    rail(b,(4.61,-.34,3.61),(4.61,2.48,3.61))
    rail(b,(4.61,3.54,3.61),(4.61,8.52,3.61))
    b.finish(coll,"East | pierced stone stair rail")
    b=Batch()
    for y in (-.34,5.97):
        b.lathe((4.62,y,0),[(0,.45),(.29,.45),(.41,.32),(1.97,.31),(2.1,.41),
                            (2.20,.44),(3.35,.42)],trim,8,pi/8)
        for z,r,h in ((.15,.465,.052),(.41,.346,.31),(1.88,.341,.065),(2.11,.43,.071)):
            b.lathe((4.62,y,z),[(0,r),(.019,r+.022),(h-.018,r+.022),(h,r)],dark,8,pi/8)
            b.ring((4.62,y,z+h-.018),r+.024,.013,gold,n=16)
        for k in range(8):
            x=4.62+.29*cos(pi*k/4)
            yy=y+.29*sin(pi*k/4)
            b.lathe((x,yy,.61),[(0,.085),(.16,.066),(1.15,.06),(1.31,.08)],dark,10)
    for y in (1.33,4.5,7.5):
        arch(b,(4.69,y,0),Y,1.33,2.08,3.21,.24,.43,nseg=9)
    b.finish(coll,"East | small undercroft arches",.004)


def shell():
    quarry()
    end_walls()
    structure()
    pavement()
    gallery()

