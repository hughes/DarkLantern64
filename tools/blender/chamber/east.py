"""The navigators' three gilt reliefs on the east gallery wall."""
from math import cos, pi, sin, tau
from random import Random

from mathutils import Vector

from atelier import Batch, X, Y, Z, collection, light, material
import stonework as s


# Right and out from the perspective of a viewer looking across the nave.
RIGHT, OUT = -Y, -X
SPRING = 5.42
SPAN = 1.306


def _ogee(side, t, offset=0):
    # A vertical spring and a reverse curve approaching the crocketed point.
    x = side*(SPAN+offset)*(1 - 2.55*t*t + 1.55*t**3)
    h = SPRING + (1.475+offset)*(1.23*t - 1.15*t*t + .92*t**3)
    return x*RIGHT + h*Z


def _surround(coll, origin, sill, name):
    b = Batch()
    face = origin + .225*OUT
    for side in (-1,1):
        base = face + side*(SPAN+.122)*RIGHT
        b.box(base-.274*OUT+(SPRING+sill)/2*Z, (.56,.253,SPRING-sill), s.trim)
        b.lathe(base, [(sill,.145), (sill+.083,.145), (sill+.158,.099),
                       (SPRING-.209,.099), (SPRING-.103,.145), (SPRING,.145)], s.dark, 12)
        for z, r in ((sill+.073,.147), (sill+.183,.102), (SPRING-.23,.102),
                     (SPRING-.094,.145), (SPRING-.018,.155)):
            b.ring(base+z*Z, r, .013, s.gold, n=20)
        # Twisted shafts and the clustered rolls continue the profiles upstairs.
        for j in range(6):
            path = []
            for k in range(41):
                z = sill+.164+(SPRING-sill-.37)*k/40
                a = j*pi/3 + side*3.5*z
                path.append(base + z*Z + .097*(cos(a)*OUT + sin(a)*RIGHT))
            b.path(path, .011, s.bronze, Z, 6)
        for j in range(14):
            start, end = (j+.016)/14, (j+.984)/14
            block = [face + _ogee(side,t,r) for t,r in
                     ((start,0), (end,0), (end,.265), (start,.265))]
            b.solid(block, -.558*OUT, s.stone[(j+2)%6])
        for offset, radius, mat in ((-.01,.039,s.dark), (.035,.011,s.gold),
                                    (.091,.023,s.lightstone), (.18,.017,s.bronze), (.241,.042,s.trim)):
            b.path([face + _ogee(side,i/36,offset) for i in range(37)], radius, mat, X, 10)
        for i in range(1,8):
            p = face + _ogee(side,i/8,.267)
            along = (_ogee(side,i/8+.01) - _ogee(side,i/8-.01)).normalized()
            across = OUT.cross(along)
            b.star(p, .082, s.lightstone, along, across, 4, .41, .06)
            b.rod(p+.042*OUT, p+.075*OUT, .021, s.gold, 8)
    b.lathe(face, [(7.042,.035),(7.122,.098),(7.169,.095),(7.218,.039),(7.35,.006)], s.bronze, 12)
    b.ring(face+7.165*Z,.099,.013,s.gold,n=24)
    for height, depth, width, thick, mat in ((-.2,.397,2.983,.15,s.dark),
                                             (-.13,.428,3.039,.029,s.gold),
                                             (-.067,.54,3.247,.121,s.trim),
                                             (0,.55,3.25,.021,s.lightstone)):
        b.box(origin+(sill+height)*Z+.048*OUT, (depth,width,thick), mat)
    b.finish(coll, name+" | ogee and barley-twist shafts", .002, origin)


class _Relief:
    """Polished brass, shell and red porphyry on a blind green panel."""
    def __init__(self, origin, center, jade, shell, gilt):
        self.center = origin + center*Z
        self.jade, self.shell, self.gilt = jade, shell, gilt
        self.b = Batch()

    def at(self, point, depth=.02):
        x,z = point
        return self.center + x*RIGHT + z*Z + depth*OUT

    def line(self, pts, radius=.009, mat=None, depth=.024, closed=False):
        self.b.path([self.at(p,depth) for p in pts], radius, mat or self.gilt, X, 6, closed)

    def plate(self, pts, mat=None, depth=.025):
        self.b.solid([self.at(p,depth) for p in pts], -.013*OUT, mat or self.gilt)

    def star(self, x, z, r, n=4, mat=None, depth=.026):
        self.b.star(self.at((x,z),depth),r,mat or self.shell,RIGHT,Z,n,.33,.016)

    def cartouche(self, bottom, label, coll, seed):
        origin = self.center - self.center.z*Z
        board = Batch()
        for sign in (-1,1):
            edge = [origin+bottom*Z+sign*SPAN*RIGHT]
            edge.extend(origin+_ogee(sign,j/36) for j in range(37))
            board.solid(edge+[origin+bottom*Z], -.112*OUT, self.jade)
            for r, width, mat in ((-.094,.012,self.gilt),(-.053,.017,s.bronze)):
                p = origin+.008*OUT
                points = [p+(bottom-r)*Z, p+(bottom-r)*Z+sign*(SPAN+r)*RIGHT]
                points.extend(p+_ogee(sign,j/36,r) for j in range(37))
                board.path(points,width,mat,X,8)
            for i in range(11):
                p = origin + _ogee(sign,(i+.5)/11,-.167) + .006*OUT
                board.star(p,.034,self.gilt,RIGHT,Z,4,depth=.009)
        board.finish(coll,label+" | recessed malachite",origin=origin)
        # A small field of gilded stars leads the eye up to the apex.
        rng = Random(seed)
        for j in range(27):
            h = rng.uniform(5.96,6.485)
            u = rng.uniform(-1,1)*(6.59-h)*.73
            p = origin + u*RIGHT + h*Z + .009*OUT
            self.b.star(p,rng.uniform(.011,.032),self.gilt,RIGHT,Z,4,depth=.009)
        self.b.finish(coll,label+" | gilt and shell relief",origin=self.center)

    def ship(self):
        # A carrack under a square sail below the guiding stars.
        for k in range(3):
            self.line([(x,.032*sin(15*x+1.6*k)-.716-.084*k) for x in
                       (-1.08+i*.03 for i in range(73))],.012,self.shell)
        self.plate([(-1,.064),(-.68,-.092),(.54,-.092),(1,.15),(.81,-.324),
                    (.537,-.611),(-.48,-.611),(-.809,-.369)],s.bronze)
        self.line([(-.96,.018),(-.68,-.127),(.53,-.127),(.94,.084)],.027,depth=.049)
        self.line([(-.826,-.275),(-.58,-.44),(.58,-.44),(.834,-.239)],.016,depth=.044)
        for i in range(-4,5):
            self.star(i*.147,-.274,.042,4,self.shell,.043)
        self.line([(-.083,-.102),(-.083,1.55)],.024)
        self.plate([(-.084,1.54),(.53,1.445),(.289,1.348),(-.084,1.346)],s.red,.046)
        self.line([(-.829,1.143),(.431,1.143)],.018)
        self.line([(-.975,.079),(-.083,1.395),(.965,.102)],.008)
        self.plate([(.259,1.064),(.829,.213),(.56,.146)],self.shell,.04)
        self.plate([(-.705,1.112),(.232,1.112),(.35,.862),(.375,.54),(.255,.179),
                    (-.602,.179),(-.545,.475),(-.57,.817)],self.shell,.056)
        self.star(-.145,.641,.319,8,s.red,.073)
        self.star(-.145,.641,.142,4,self.gilt,.096)
        self.line([(-.72,1.257),(-.961,1.68),(-.599,1.74),(-.27,2.108),
                   (.11,1.874),(.471,1.879),(.816,1.597)],.006)
        for x,z,r in ((-.72,1.257,.06),(-.961,1.68,.077),(-.599,1.74,.054),(-.27,2.108,.162),
                      (.11,1.874,.056),(.471,1.879,.086),(.816,1.597,.075)):
            self.star(x,z,r,8)

    def planisphere(self):
        # Gilt hour scale, polar circles and an inclined ecliptic.
        for r,w,mat in ((.919,.028,s.bronze),(.864,.012,self.gilt),(.76,.012,self.gilt),
                        (.594,.008,s.bronze),(.403,.008,s.bronze),(.224,.008,s.bronze)):
            self.b.ring(self.at((0,0)),r,w,mat,X,n=96)
        for i in range(96):
            a = i*tau/96
            d = RIGHT*cos(a) + Z*sin(a)
            r = .783 if i%4==0 else .819
            self.b.rod(self.at((0,0))+r*d,self.at((0,0))+.854*d,.008,self.shell,6)
            if i%8==0:
                self.b.rod(self.at((0,0))+.175*d, self.at((0,0))+.74*d, .004, self.gilt, 5)
        for sign in (-1,1):
            self.line([(.681*cos(t), .309*sin(t)+sign*.279*cos(t))
                       for t in (tau*i/72 for i in range(72))],.012,self.shell,.043,True)
        self.star(0,0,.444,8,self.gilt,.059)
        self.b.rod(self.at((0,0),.068),self.at((0,0),.115),.087,s.red,20)
        for a,b in (((-.58,.325),(-.3,.432)), ((.348,-.516),(.505,-.381)),
                    ((-.477,-.362),(-.323,-.244)), ((.228,.511),(.425,.439))):
            self.line([a,b],.006,depth=.055)
            for x,z in (a,b):
                self.star(x,z,.055,4,self.shell,.06)

    def swan(self):
        # Fan of overlapping flight feathers. Each plate has its own chased shaft.
        for i in range(8):
            root = (-.346+.081*i,-.294+.026*i)
            tip = (-1.072+.049*i+.011*i*i,.117+.143*i)
            depth = .023+i*.007
            x,z = tip
            self.plate([root,(x+.192,z-.173),tip,(x+.119,z+.009),
                        (root[0]+.167,root[1]+.061)],self.shell,depth)
            self.line([root,(x+.136,z-.081)],.009,self.gilt,depth+.006)
        self.plate([(-1,-.196),(-.37,-.239),(.127,.093),(.34,.011),(.576,-.07),
                    (.674,-.222),(.485,-.431),(.067,-.537),(-.528,-.45)],self.gilt,.087)
        neck = [(.486,-.185),(.55,.041),(.416,.222),(.352,.41),(.408,.61),(.547,.711),(.715,.668)]
        self.line(neck,.079,self.gilt,.079)
        self.plate([(.575,.64),(.646,.77),(.786,.741),(.932,.623),(.691,.575)],self.shell,.109)
        self.b.rod(self.at((.702,.68),.099),self.at((.702,.68),.136),.024,s.border,10)
        self.star(.014,-.259,.16,8,s.red,.108)
        for z in (-.68,-.797):
            self.line([(x,z+.038*sin(11*x)) for x in (-1.04+i*.04 for i in range(53))],.01,self.shell)


def build():
    coll = collection("14 | East gallery charts")
    jade = material("Gallery | Deep malachite",(.018,.132,.109),.39,grain=.125,scale=3)
    shell = material("Gallery | Mother of pearl",(.781,.65,.395),.32,.24,.041)
    gilt = material("Gallery | Gold repoussé",(.855,.478,.106),.37,.58,.076)
    for i,(name,sill,center) in enumerate((("The carrack",2.16,3.316),
                                           ("The pole",4.055,5.16),("The swan",4.055,5.16))):
        origin = Vector((7.54,s.BAYS[i],0))
        _surround(coll,origin,sill,name)
        panel = _Relief(origin,center,jade,shell,gilt)
        (panel.ship,panel.planisphere,panel.swan)[i]()
        panel.cartouche(sill,name,coll,i+71)

    # One low candle bowl on the landing. Both outer bays use the aisle lamps.
    p = Vector((7.305,-.912,4.065))
    bronze, flames = Batch(), Batch()
    wax = material("Gallery | Tallow",(.701,.473,.212),.61)
    flame = material("Gallery | Candle tips",(1,.35,.053),emission=12)
    bronze.lathe(p,[(0,.089),(.043,.067),(.083,.18),(.097,.18)],s.bronze,20)
    for dx,dy,h in ((-.021,-.084,.205),(.041,.008,.31),(-.038,.079,.167)):
        q = p+dx*X+dy*Y+.092*Z
        bronze.lathe(q,[(0,.041),(h-.01,.039),(h,.043)],wax,14)
        flames.lathe(q+h*Z,[(0,.004),(.015,.017),(.064,.001)],flame,8)
    bronze.finish(coll,"The pole | landing votives",origin=p)
    flames.finish(coll,"The pole | wicks",origin=p).visible_shadow = False
    light(coll,"The pole | votive glow",p-.182*X+.408*Z,22,(1,.384,.083),.114)
    return coll
