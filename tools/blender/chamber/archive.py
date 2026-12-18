"""The western manuscript presses and a chart-maker's desk, facing east."""
from math import cos, pi, sin, tau
from random import Random

from mathutils import Vector

from atelier import Batch, X, Y, Z, collection, light, material


class _Palette:
    def __init__(self):
        self.oak = material("Archive | Fumed oak", (.102, .046, .022), .48, grain=.17, scale=6)
        self.burl = material("Archive | Oak burr", (.169, .075, .03), .43, grain=.12, scale=11)
        self.recess = material("Archive | Ebonised oak", (.026, .015, .01), .58, grain=.12)
        self.stone = [material("Archive | Cut stone %d" % i, tuple(c*v for c in (.34, .286, .226)),
                               .63, grain=.34) for i, v in enumerate((.78, .99, .92))]
        self.marble = material("Archive | Serpentine", (.036, .073, .072), .34, grain=.15)
        self.gold = material("Archive | Gold tooling", (.81, .461, .135), .28, .78, .044)
        self.brass = material("Archive | Aged brass", (.355, .17, .04), .37, .72, .072)
        self.paper = material("Archive | Vellum", (.67, .466, .231), .73, grain=.048, scale=8)
        self.edges = material("Archive | Deckled pages", (.413, .263, .136), .76, grain=.045)
        self.ink = material("Archive | Iron gall", (.012, .022, .031), .32)
        self.seal = material("Archive | Sealing wax", (.406, .027, .014), .4)
        self.wax = material("Archive | Beeswax", (.76, .54, .27), .55)
        self.flame = material("Archive | Wicks", (1, .41, .07), .38, emission=13)
        hides = {"Oxblood": (.236,.037,.026), "Sienna": (.292,.107,.034), "Moss": (.081,.104,.042),
                 "Indigo": (.033,.055,.102), "Morocco": (.134,.023,.028), "Ochre": (.394,.208,.067),
                 "Russet": (.16,.067,.033), "Blue spruce": (.028,.106,.106), "Umber": (.071,.031,.017)}
        self.hide = [material("Goatskin | " + name, rgb, .48, grain=.047, scale=16)
                     for name, rgb in hides.items()]


def _arch(y, bay, coll, m):
    b = Batch()
    mid = Vector((-7.205, y, 0))
    spring = 3.92

    def curve(s, t, offset=0):
        span = (2.025 + offset)*(1 - 2.12*t*t + 1.12*t**3)
        rise = (2.09 + offset)*(1.3*t - 1.12*t*t + .82*t**3)
        return mid + s*span*Y + (spring + rise)*Z

    for side in (-1, 1):
        p = mid - .10*X + side*2.195*Y
        for i in range(9):
            b.box(p - .184*X + (i+.5)*spring/9*Z, (.566,.316,spring/9-.009), m.stone[i%3])
        b.lathe(p, [(0,.177), (.16,.18), (.21,.158), (.27,.135), (.82,.135),
                    (.90,.16), (.962,.16), (1.04,.103), (3.61,.103), (3.66,.132),
                    (3.82,.181), (3.91,.184)], m.marble, 12)
        for h, r in ((.221,.149), (.82,.139), (.954,.161), (1.06,.106),
                     (3.61,.105), (3.69,.141), (3.84,.18)):
            b.ring(p+h*Z, r, .012, m.gold, n=24)
        for j in (-1, 0, 1):
            offset = .102*(X*cos(j*.75) + Y*sin(j*.75))
            b.rod(p+offset+1.04*Z, p+offset+3.61*Z, .012, m.brass)
        b.box(p-.13*X+3.918*Z, (.63,.431,.102), m.stone[1])
        for i in range(15):
            t, u = (i+.022)/15, (i+.978)/15
            b.solid([curve(side,t), curve(side,u), curve(side,u,.335), curve(side,t,.335)],
                    -.4*X, m.stone[(i+bay)%3])
            if i % 2 == 1:
                b.star(curve(side,(i+.5)/15,.178), .068, m.brass, Y, Z, n=4, depth=.036)
        for offset, size, mat in ((-.006,.045,m.marble), (.052,.013,m.gold), (.104,.016,m.stone[1]),
                                  (.252,.022,m.brass), (.3,.038,m.stone[0]), (.335,.009,m.gold)):
            b.path([curve(side,j/32,offset) for j in range(33)], size, mat, X, 10)
        # A closed wooden tympanum behind the tracery leaves the masonry intact.
        pts = [curve(side,j/24) - .29*X for j in range(25)]
        b.solid(pts+[mid-.29*X+spring*Z], -.078*X, m.oak)
    b.finish(coll, "Press %d | limestone archivolt and engaged columns" % bay, .002, mid)

    b = Batch()
    center = mid - .237*X + 5.018*Z
    b.rod(center-.063*X, center, .463, m.marble, 64)
    for r, size, mat in ((.477,.034,m.burl), (.444,.012,m.gold), (.375,.011,m.brass)):
        b.ring(center, r, size, mat, X, 64)
    for i in range(24):
        d = Y*cos(i*tau/24) + Z*sin(i*tau/24)
        b.rod(center+.391*d, center+.433*d, .006, m.gold, 6)
    if bay == 1:
        b.star(center, .338, m.gold, Y, Z, n=16, inner=.48, depth=.065)
        b.rod(center, center+.065*X, .134, m.brass, 32)
    elif bay == 2:
        for j in range(3):
            angle = pi*j/3
            u = Y*cos(angle) + Z*sin(angle)
            v = X.cross(u)
            b.path([center+.015*X+.34*u*cos(i*tau/48)+.137*v*sin(i*tau/48)
                    for i in range(48)], .011, m.gold, X, 8, True)
        b.star(center+.016*X, .121, m.gold, Y, Z)
    else:
        def crescent(a, inward):
            return center + .013*X - (.295-.184*inward)*Y*sin(a) + .3*Z*cos(a)
        for i in range(24):
            t, u = .025+i*(pi-.05)/24, .025+(i+1)*(pi-.05)/24
            b.add([crescent(t,0), crescent(t,1), crescent(u,1), crescent(u,0)], [(0,1,2,3)], m.gold)
        b.star(center + .123*Y, .14, m.gold, Y, Z)
    for sign in (-1, 1):
        p = center + sign*1.025*Y - .694*Z
        b.ring(p, .169, .021, m.burl, X)
        b.star(p, .126, m.brass, Y, Z)
        b.path([center + sign*(.27+.76*t)*Y - (.338+.184*t+.273*sin(t*pi))*Z
                for t in (j/20 for j in range(21))], .021, m.brass, X)
    b.finish(coll, ("Sol | folios", "Astrolabe | charts", "Luna | ephemerides")[bay-1], origin=center)


def _joinery(y, bay, coll, m):
    b = Batch()
    mid = Vector((-7.30, y, 0))
    def timber(x, h, depth, width, height, mat):
        b.box((x,y,h), (depth,width,height), mat)
    timber(-7.505,.46,.66,4.06,.92,m.recess)
    timber(-7.48,.084,.712,4.10,.165,m.burl)
    timber(-7.48,.174,.715,4.087,.019,m.brass)
    timber(-7.469,.925,.686,4.067,.085,m.burl)
    timber(-7.469,.879,.675,4.064,.022,m.gold)
    timber(-7.58,2.45,.08,4.05,3.015,m.recess)
    for i in range(4):
        b.box((-7.392,y+(i-1.5)*1.315,2.45), (.354,.082,3.01), m.oak)
        b.box((-7.21,y+(i-1.5)*1.315,2.45), (.024,.018,2.98), m.brass)
    for i in range(8):
        z = .975 + .419*i
        timber(-7.392,z,.352,3.945,.047,m.oak)
        timber(-7.206,z,.037,4.022,.052,m.burl)
        timber(-7.186,z+.009,.008,4.023,.008,m.brass)
    timber(-7.375,3.99,.415,4.06,.091,m.burl)
    timber(-7.371,4.055,.431,4.067,.046,m.brass)
    for j in range(6):
        p = Vector((-7.166,y+(j-2.5)*.659,.526))
        b.box(p-.016*X, (.037,.639,.664), m.oak)
        def field(depth, w):
            k = .071
            return [p + depth*X + a*Y + c*Z for a,c in
                    ((-w+k,-w),(w-k,-w),(w,-w+k),(w,w-k),(w-k,w),(-w+k,w),(-w,w-k),(-w,-w+k))]
        b.strip([field(.002,.282), field(.024,.247), field(.027,.235), field(.011,.212)],m.burl)
        b.path(field(.027,.238), .006, m.brass, X, 6, True)
        b.star(p+.012*X, .199, m.brass, Y, Z, n=4, inner=.36, depth=.022)
        b.rod(p+.012*X, p+.046*X, .029, m.gold, 10)
        b.ring(p+.044*X-.04*Z, .047, .007, m.gold, X, n=16)
    b.finish(coll, "Press %d | oak rails and six panelled doors" % bay, .0018, mid)


def _book(b, m, p, u, v, w, depth, width, height, hide, gilt):
    """Bind a volume around centre p, with its rounded spine facing u."""
    d, a, h = depth/2, width/2, height/2
    def block(c, dx, dy, dz, mat):
        b.solid([c + i*dx*u + j*dy*v - dz*w for i,j in ((-1,-1),(1,-1),(1,1),(-1,1))],
                2*dz*w, mat)
    block(p-.003*u, d-.009, a-.005, h-.008, m.edges)
    for sign in (-1, 1):
        block(p+sign*(a-.003)*v, d-.006, .003, h, hide)
    def spine(z, lift):
        return [p + (d-.008+lift+.012*sin(j*pi/6))*u + a*v*cos(j*pi/6) + z*w for j in range(7)]
    b.strip([spine(-h,0),spine(h,0)], hide)
    for f in (-.81, -.53, .53, .81):
        b.strip([spine(f*h-.004,.002),spine(f*h+.004,.002)], m.gold if gilt else hide)
    if gilt:
        block(p+(d+.004)*u, .001, a*.75, .335*h, m.recess)
        b.star(p+(d+.005)*u, min(.025,.66*a), m.gold, v, w, 4, depth=.003)


def _roll(b, m, p, radius, length):
    q = p - length*X
    b.rod(q,p,radius,m.paper,14)
    for t in (.2,.76):
        c = p - t*length*X
        b.rod(c-.008*X,c+.008*X,radius+.002,m.seal,14)
    b.rod(p,p+.002*X,.61*radius,m.edges,14)
    b.rod(p+.002*X,p+.004*X,.32*radius,m.recess,12)
    b.ring(p+.002*X,.775*radius,.002,m.edges,X,14,4)


def _shelves(y, bay, coll, m):
    b = Batch()
    rng = Random(931 + bay)
    for row in range(7):
        for col in (-1,0,1):
            base = Vector((-7.38, y + 1.315*col, 1 + row*.419))
            # Mix upright sets with stacks of folios and tied chart rolls.
            stack = rng.random() < .54
            left = -.603
            if stack:
                if rng.random() < .41:
                    for k in range(3):
                        for j in range(4-k):
                            _roll(b, m, base+rng.uniform(.12,.174)*X+(-.55+.108*j+.054*k)*Y+
                                  (.052+.09*k)*Z, .052, .282)
                    left = -.13
                else:
                    z = 0
                    for _ in range(rng.randint(2,4)):
                        thick = rng.uniform(.048,.083)
                        p = base + rng.uniform(-.006,.027)*X + rng.uniform(-.435,-.403)*Y + (z+thick/2)*Z
                        _book(b, m, p, X, Z, -Y, .231, thick, rng.uniform(.267,.319),
                              rng.choice(m.hide), rng.random()<.61)
                        z += thick
                    left = -.214
            family = rng.choice(m.hide)
            standard = rng.uniform(.254,.334)
            while left < .53:
                width = min(rng.uniform(.048,.113), .598-left)
                if width < .046:
                    break
                depth = rng.uniform(.204,.269)
                height = rng.uniform(.196,.348) if rng.random()<.44 else standard + rng.uniform(-.013,.013)
                p = base + (left+width/2)*Y + height/2*Z + rng.uniform(-.005,.022)*X
                _book(b, m, p, X, Y, Z, depth, width, height,
                      family if rng.random()<.49 else rng.choice(m.hide), rng.random()<.53)
                left += width + rng.uniform(.003,.016)
    b.finish(coll, "Press %d | bound manuscripts and chart rolls" % bay, origin=(-7.38,y,1))


def _desk(coll, m):
    b = Batch()
    foot = Vector((-6.31,0,0))
    top = foot + .83*Z
    for side in (-1, 1):
        p = foot + .844*side*Y
        b.box(p+.056*Z, (.791,.141,.112), m.burl)
        for s in (-1, 1):
            leg = p + .225*s*X
            b.lathe(leg, [(.077,.086), (.179,.086), (.211,.063), (.319,.049), (.389,.067),
                          (.409,.064), (.647,.051), (.689,.086), (.764,.085)], m.oak, 10)
            b.ring(leg+.191*Z,.074,.009,m.brass, n=16)
        b.box(p+.716*Z,(.784,.146,.092),m.oak)
        b.box(p+.233*Z,(.45,.109,.086),m.oak)
        b.box(foot+.321*side*X+.694*Z, (.071,1.865,.107),m.oak)
    b.box(foot+.233*Z, (.124,1.849,.093), m.oak)
    for i in range(4):
        b.box(top+(i-1.5)*.214*X-.038*Z, (.212,2.152,.076), m.burl if i%2 else m.oak)
    b.box(top+.426*X-.042*Z, (.014,2.15,.017), m.brass)
    b.finish(coll,"Chart-maker | oak trestle desk", .005, foot)

    b = Batch()
    pile = top - .746*Y
    for i, angle in enumerate((.25,-.17,.044)):
        u = cos(angle)*X + sin(angle)*Y
        _book(b,m,pile+(.032+.064*i)*Z,u,Z,u.cross(Z),.332-.02*i,.064,.451-.022*i,m.hide[i],True)
    for i in range(2):
        _roll(b,m,pile-.191*X+(.053-.094*i)*Y+.046*Z,.046,.22)
    # A loose celestial plate with concentric scales, ochre radial rules and seal.
    page = top - .061*Y + .006*Z
    b.box(page-.002*Z, (.564,.792,.003),m.edges, -.146)
    b.box(page, (.592,.737,.003), m.paper)
    center = page-.092*Y+.002*Z
    for r in (.074,.132,.195,.21):
        b.ring(center,r,.0012,m.ink,n=56,sides=4)
    for i in range(16):
        d = cos(tau*i/16)*X+sin(tau*i/16)*Y
        b.rod(center+.074*d,center+.209*d,.0013,m.seal if i%4==0 else m.ink,4)
    b.star(center,.072,m.ink,depth=.001)
    for i in range(17):
        c = page+(.255-.024*i)*X+.151*Y+.002*Z
        b.rod(c,c+(.124-.008*(i%5))*Y,.0018,m.ink,4)
    seal = page+.208*X+.267*Y
    b.rod(seal,seal+.013*Z,.038,m.seal,14)
    b.star(seal+.013*Z,.027,m.gold,depth=.0017)

    pot = top + .185*X + .461*Y
    b.lathe(pot, [(0,.067),(.071,.067),(.093,.038),(.115,.042)], m.ink, 12)
    b.ring(pot+.109*Z,.043,.005,m.gold,n=16)
    nib = pot+.093*Z
    direction = (.78*Z+.43*Y-.12*X).normalized()
    b.rod(nib,nib+.383*direction,.004,m.edges,6)
    for side in (-1,1):
        for i in range(21):
            t = (i+.5)/21
            p = nib+(.118+.243*t)*direction
            q = p+.053*direction+side*sin(pi*t)**.65*.04*(.84*Y-.45*Z)
            b.add([p,p+.013*direction,q+.011*direction,q], [(0,1,2,3)], m.paper)
    b.finish(coll,"Chart-maker | vellum, quill and seal", origin=top)

    b, flames = Batch(), Batch()
    candles = top-.162*X+.728*Y
    for dx,dy,h in ((-.108,.043,.383),(.072,.125,.243),(.065,-.093,.162)):
        p = candles + dx*X + dy*Y
        b.lathe(p, [(0,.082),(.017,.082),(.036,.051),(.071,.036),(.083,.075),(.097,.075)],
                m.brass, 16)
        b.lathe(p, [(.096,.047),(.093+h,.045),(.1+h,.039),(.09+h,.021)], m.wax, 20)
        for j in range(5):
            a = tau*j/5 + h
            q = p + .044*(cos(a)*X+sin(a)*Y) + (.094+h)*Z
            b.rod(q, q-(.02+.016*j)*Z,.005,m.wax,6,.002)
        wick = p + (.09+h)*Z
        b.rod(wick,wick+.022*Z,.003,m.ink,6)
        flames.lathe(wick, [(.013,.003),(.028,.014),(.044,.012),(.079,.0007)], m.flame, 10)
    b.finish(coll,"Chart-maker | beeswax and brass sconces", origin=candles)
    flames.finish(coll,"Chart-maker | three flames", origin=candles).visible_shadow = False
    light(coll, "Chart-maker | candlelight", candles + .487*Z + .093*X, 38, (1,.419,.127), .12)


def build():
    coll = collection("10 | West archive")
    m = _Palette()
    for bay, y in enumerate((-6, 0, 6), start=1):
        _arch(y,bay,coll,m)
        _joinery(y,bay,coll,m)
        _shelves(y,bay,coll,m)
    _desk(coll,m)
    return coll
