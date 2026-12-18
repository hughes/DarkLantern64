"""Warm practical lighting and metalwork in the chamber."""
from random import Random
from atelier import *
import stonework as s


def glass_mat(name, rgb, energy):
    # The actual light source is a small independent lamp inside each cage.
    m=material(name,rgb,rough=.28)
    tree=m.node_tree
    bright=tree.nodes.new("ShaderNodeEmission")
    bright.inputs['Color'].default_value=(*rgb,1)
    bright.inputs['Strength'].default_value=energy
    bright.location=(-150,-100)
    eye=tree.nodes.new("ShaderNodeLightPath")
    eye.location=(-500,260)
    blend=tree.nodes.new("ShaderNodeMixShader")
    blend.location=(100,180)
    clear=tree.nodes.new("ShaderNodeBsdfTransparent")
    clear.location=(-170,150)
    reflect=tree.nodes.new("ShaderNodeMath")
    reflect.operation="MAXIMUM"
    reflect.location=(-210,470)
    tree.links.new(eye.outputs["Is Camera Ray"],reflect.inputs[0])
    tree.links.new(eye.outputs["Is Glossy Ray"],reflect.inputs[1])
    tree.links.new(reflect.outputs[0],blend.inputs[0])
    tree.links.new(clear.outputs[0],blend.inputs[1])
    tree.links.new(bright.outputs[0],blend.inputs[2])
    tree.links.new(blend.outputs[0],tree.nodes["Material Output"].inputs[0])
    return m


def cage(c,idx,where,direction,strong):
    origin=Vector(where)
    wall=-direction
    side=Z.cross(wall)
    b=Batch()
    # The arm emerges from the engaged shaft and curls down into the bail.
    b.rod(origin+wall*.41+Z*.24,origin+wall*.41+Z*.79,.052,s.bronze,8)
    b.rod(origin+wall*.6+Z*.67,origin+Z*.67,.028,s.bronze,10)
    b.rod(origin+wall*.37+Z*.715,origin+wall*.37+Z*.525,.038,s.gold,8)
    for sign in (-1,1):
        b.path([origin+wall*(.212+.185*cos(j*pi/16))+Z*(.467+.18*sin(j*pi/16))+
                sign*.024*side for j in range(17)],.018,s.bronze,side)
    b.ring(origin+.524*Z,.084,.015,s.gold,axis=side,n=20)
    b.rod(origin+.59*Z,origin+.69*Z,.011,s.gold,8)
    b.lathe(origin,[(-.485,.009),(-.434,.048),(-.40,.036),(-.346,.089),(-.31,.086),(-.245,.174),
                    (-.201,.196),(-.185,.187)],s.bronze,8)
    b.lathe(origin,[(.212,.189),(.249,.216),(.27,.22),(.36,.099),(.405,.09),(.42,.065),
                    (.456,.037),(.502,.016)],s.bronze,8)
    b.lathe(origin,[(-.192,.15),(.012,.188),(.22,.169)],glass,8)
    for h,r in [(-.393,.035),(-.24,.18),(-.19,.18),(-.15,.163),(.009,.19),(.20,.18),(.265,.22),(.385,.098)]:
        b.ring(origin+h*Z,r,.012,s.gold,n=8)
    for i in range(8):
        a=tau*i/8
        d=X*cos(a)+Y*sin(a)
        t=Z.cross(d)
        b.path([origin+d*r+Z*h for h,r in [(-.29,.14),(-.19,.166),(0,.195),(.225,.179),(.26,.221)]],
               .014,iron,t)
        for sign in (-1,1):
            b.path([origin+d*.186+Z*(.005+.16*sin(u))+t*(sign*.053*cos(u)) for u in (0,pi/4,pi/2)],
                   .009,s.bronze,d,6)
        b.rod(origin+d*.223+Z*.26,origin+d*.226+Z*.35,.023,s.gold,8,.002)
    obj=b.finish(c,"Lantern %02d | chased cage"%idx,origin=origin)
    lamp=light(c,"Lantern %02d | amber"%idx,origin,strong,(1,.302,.065),.15)
    lamp.parent=obj
    lamp.location=(0,0,0)


def candle(b,pt,r,h,rng):
    p=Vector(pt)
    b.lathe(p,[(0,r*1.10),(.035,r),(h-.026,r),(h-.006,r*1.08),(h,r*.88),(h-.014,r*.49)],wax,13)
    for _ in range(3):
        a=rng.random()*tau
        q=p+Vector((cos(a)*r,sin(a)*r,h-.017))
        b.rod(q,q-Z*rng.uniform(.025,.095),.011,wax,n=6,end=.007)
    b.rod(p+Z*(h-.021),p+Z*(h+.029),.005,iron,6)
    b.lathe(p+Z*h,[(.012,.006),(.034,.022),(.058,.018),(.11,.001)],flame,9)


def candelabrum(c,where,idx,rng):
    b=Batch()
    p=Vector(where)
    b.lathe(p,[(0,.313),(.07,.313),(.09,.237),(.14,.19),(.23,.145),(.26,.19),
               (.31,.175),(.39,.098),(.75,.066),(.85,.087),(.91,.143),(.982,.137),
               (1.08,.08),(1.48,.056),(1.54,.124),(1.66,.133),(1.72,.05)],s.bronze,12)
    for z,r in [(.084,.285),(.25,.18),(.42,.10),(.93,.148),(1.06,.095),(1.57,.125)]:
        b.ring(p+z*Z,r,.017,s.gold,n=24)
    for j in range(7):
        a=j*tau/6
        axis=Vector((cos(a),sin(a),0))
        e=Z.cross(axis)
        base=p+1.72*Z
        if j<6:
            b.path([p+r*axis+h*Z for h,r in [(.97,.08),(1.05,.235),(1.06,.34),(1.11,.409),
                                                (1.29,.42),(1.38,.38)]],.034,s.bronze,e)
            b.ring(p+.26*axis+Z*1.19,.125,.015,s.gold,e,20)
            base=p+.38*axis+1.38*Z
        b.lathe(base,[(-.014,.041),(.04,.105),(.066,.112),(.067,.068)],s.gold,12)
        candle(b,base+.056*Z,.046,.39 if j==6 else rng.uniform(.18,.32),rng)
    obj=b.finish(c,"Seven lights %02d"%idx,origin=p)
    lamp=light(c,"Candle pool %02d"%idx,p+Z*1.903,109,(1,.302,.067),.30)
    lamp.parent=obj
    lamp.location=Z*1.903


def lamps():
    global wax,iron,glass,flame
    c=collection("11 | Lanterns and votives")
    rng=Random(125)
    wax=material("Tallow",(.72,.516,.288),.49)
    iron=material("Blackened iron",(.062,.043,.031),.39,.82,.15)
    glass=glass_mat("Amber panes",(1,.34,.049),13)
    flame=glass_mat("Flame | honey heart",(1,.44,.085),38)
    for j,sign in enumerate((-1,1)):
        for i,y in enumerate((-9,-3)):
            cage(c,4*j+i+1,(sign*3.14,y,2.62 if i%2 else 2.84),-sign*X,126 if i else 65)
        cage(c,4*j+3,(sign*4.25,1.90,2.68),-Y,101)
        candelabrum(c,(sign*2.39,7.44,.55),j+1,rng)
        light(c,"North | reflected gold",(sign*2.63,7.97,1.84),31,(1,.34,.075),.49)
        for i,y in enumerate((-3,3)):
            b=Batch()
            p=Vector((sign*4.25,y-1.01,0))
            for k in range(8):
                q=p+Vector((rng.uniform(-.35,.35),rng.uniform(-.2,.14),0))
                candle(b,q,rng.uniform(.035,.059),rng.uniform(.12,.38),rng)
            b.finish(c,"Votives | pier foot",origin=p)
            light(c,"Votives | floor pool",p+.4*Z,27,(1,.238,.045),.19)
        for y in (-7.97,7.97):
            if j==0 and y>0:
                continue
            cage(c,9+j*2+int(y>0),(sign*7.33,y,5.12),-sign*X,58)
    cage(c,13,(4.62,5.24,2.22),-Y,68)
    cage(c,14,(7.05,-3.0,3.76),-X,107)
    # A separate portable lantern with a raised bail at the foot of the stair.
    b=Batch()
    p=Vector((5.47,-6.68,.18))
    b.lathe(p,[(0,.16),(.04,.17),(.072,.14),(.095,.136)],iron,8)
    b.lathe(p,[(.09,.118),(.31,.118)],glass,8)
    b.lathe(p,[(.307,.153),(.34,.157),(.404,.078),(.45,.075),(.49,.035)],s.bronze,8)
    for z in (.084,.323,.439):
        b.ring(p+z*Z,.143 if z<.4 else .076,.009,s.gold,n=8)
    for j in range(8):
        d=X*cos(tau*j/8)+Y*sin(tau*j/8)
        b.rod(p+d*.12+.08*Z,p+d*.12+.324*Z,.009,iron,6)
    b.path([p+X*(.116*cos(tau*j/40))+Z*(.361+.291*sin(tau*j/40))
            for j in range(21)],.011,iron,Y)
    obj=b.finish(c,"Surveyor's lamp | loose prop",origin=p)
    bulb=light(c,"Surveyor's lamp | wick",p+.2*Z,22,(1,.317,.087),.06)
    bulb.parent=obj
    bulb.location=.2*Z

