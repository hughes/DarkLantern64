"""Small parametric mesh workshop for the Meridian Chamber Blender source."""
import bpy
import bmesh
from math import cos, sin, pi, tau, atan2, acos, hypot, sqrt
from mathutils import Vector

Z = Vector((0, 0, 1))
X = Vector((1, 0, 0))
Y = Vector((0, 1, 0))


def collection(name):
    out = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(out)
    return out


def material(name, color, rough=.65, metal=0, grain=0, emission=0, scale=2.1, variation=.47):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    m.use_nodes = True
    nodes = m.node_tree.nodes
    link = m.node_tree.links.new
    bs = nodes.get("Principled BSDF")
    bs.inputs["Base Color"].default_value = (*color, 1)
    bs.inputs["Metallic"].default_value = metal
    bs.inputs["Roughness"].default_value = rough
    if emission:
        bs.inputs["Emission Color"].default_value = (*color, 1)
        bs.inputs["Emission Strength"].default_value = emission
    if grain:
        def node(kind, pos):
            n = nodes.new("ShaderNode" + kind)
            n.location = pos
            return n
        coord = node("TexCoord", (-1200, 160))
        def noise(freq, detail, pos):
            n = node("TexNoise", pos)
            n.inputs["Scale"].default_value = freq
            n.inputs["Detail"].default_value = detail
            n.inputs["Roughness"].default_value = .73
            link(coord.outputs["Object"], n.inputs["Vector"])
            return n.outputs["Fac"]
        body = noise(scale, 6, (-960, 460))
        chips = noise(23, 4, (-960, 130))
        grains = noise(140, 2, (-960, -250))
        mix = node("MixRGB", (-730, 500))
        mix.blend_type = "MULTIPLY"
        mix.inputs[0].default_value = .58
        link(body, mix.inputs[1])
        link(chips, mix.inputs[2])
        tint = node("ValToRGB", (-510, 500))
        for el, pos, amount in zip(tint.color_ramp.elements, (.22,.49), (1-variation,1+variation)):
            el.position = pos
            el.color = (*(a*amount for a in color), 1)
        link(mix.outputs[0], tint.inputs[0])
        link(tint.outputs[0], bs.inputs["Base Color"])
        rng = node("MapRange", (-480, 180))
        for i, v in enumerate((.25,.75,max(.08,rough-.22),min(1,rough+.2)),1):
            rng.inputs[i].default_value = v
        link(chips, rng.inputs[0])
        link(rng.outputs[0], bs.inputs["Roughness"])
        last = None
        for i,(tex, amount) in enumerate(((body,.035),(chips,.009),(grains,.0025))):
            b = node("Bump", (-740+210*i, -175-70*i))
            b.inputs["Distance"].default_value = amount
            b.inputs["Strength"].default_value = grain
            link(tex, b.inputs["Height"])
            if last:
                link(last, b.inputs["Normal"])
            last = b.outputs[0]
        link(last, bs.inputs["Normal"])
    return m


class Batch:
    """Group repeated solids by editable architectural element, in metric space."""
    def __init__(self):
        self.v = []
        self.f = []
        self.ids = []
        self.mats = {}

    def add(self, pts, faces, mat):
        idx = self.mats.setdefault(mat, len(self.mats))
        offset = len(self.v)
        self.v.extend(tuple(p) for p in pts)
        for face in faces:
            self.f.append(tuple(offset+i for i in face))
            self.ids.append(idx)

    def solid(self, points, delta, mat):
        a = [Vector(p) for p in points]
        n = len(a)
        b = [p+Vector(delta) for p in a]
        self.add(a+b,[tuple(range(n)),tuple(reversed(range(n,n*2)))]+
                 [(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)],mat)

    def box(self, center, dims, mat, angle=0):
        x,y,z = center
        a,b,h = dims
        self.solid([(x+u*a*cos(angle)/2-v*b*sin(angle)/2,
                     y+u*a*sin(angle)/2+v*b*cos(angle)/2,z-h/2)
                    for u,v in ((-1,-1),(1,-1),(1,1),(-1,1))],(0,0,h),mat)

    def strip(self,rings,mat,loop=False):
        n, count = len(rings[0]), len(rings)
        faces = []
        for k in range(count if loop else count-1):
            l=(k+1)%count
            faces.extend((k*n+i,k*n+(i+1)%n,l*n+(i+1)%n,l*n+i) for i in range(n))
        if not loop:
            faces.extend((tuple(range(n)), tuple(range((count-1)*n,count*n))))
        self.add([p for ring in rings for p in ring],faces,mat)

    def lathe(self, center, profile, mat, n=16, phase=0):
        c=Vector(center)
        dirs=[Vector((cos(tau*i/n+phase),sin(tau*i/n+phase),0)) for i in range(n)]
        self.strip([[c+r*d+h*Z for d in dirs] for h,r in profile],mat)

    def rod(self, a, b, radius, mat, n=10, end=None):
        p,q=Vector(a),Vector(b)
        d=(q-p).normalized()
        u=d.cross(Z if abs(d.z)<.98 else X).normalized()
        v=u.cross(d)
        dirs=[u*cos(tau*i/n)+v*sin(tau*i/n) for i in range(n)]
        self.strip([[p+radius*e for e in dirs],[q+(end if end is not None else radius)*e for e in dirs]],mat)

    def path(self, pts, r, mat, axis=Z, n=8, loop=False):
        pts=list(map(Vector,pts))
        rings=[]
        for i,p in enumerate(pts):
            u=pts[(i+1)%len(pts)] if i<len(pts)-1 or loop else p
            v=pts[i-1] if i or loop else p
            t=(u-v).normalized()
            b=t.cross(axis).normalized()
            a=b.cross(t)
            rings.append([p+r*(a*cos(tau*j/n)+b*sin(tau*j/n)) for j in range(n)])
        self.strip(rings,mat,loop)

    def ring(self,center,r,thick,mat,axis=Z,n=48,sides=8):
        a=X if abs(axis.x)<.99 else Y
        b=axis.cross(a)
        self.path([Vector(center)+r*(a*cos(tau*i/n)+b*sin(tau*i/n)) for i in range(n)],
                  thick,mat,axis,sides,True)

    def star(self,center,rad,mat,a=X,b=Y,n=8,inner=.38,depth=.022):
        p=Vector(center)
        normal=a.cross(b)
        pts=[]
        for j in range(n*2):
            r=rad*(inner if j%2 else (.72 if j%4 else 1))
            pts.append(p+r*(a*cos(pi*j/n)+b*sin(pi*j/n)))
        self.add(pts+[p+normal*depth],[(j,(j+1)%(2*n),2*n) for j in range(2*n)],mat)

    def finish(self, coll, name, bevel=0, origin=None, normals=True):
        mesh=bpy.data.meshes.new(name)
        mesh.from_pydata(self.v,[],self.f)
        for m in self.mats:
            mesh.materials.append(m)
        mesh.polygons.foreach_set("material_index",self.ids)
        if normals:
            bm=bmesh.new()
            bm.from_mesh(mesh)
            bmesh.ops.recalc_face_normals(bm,faces=bm.faces[:])
            bm.to_mesh(mesh)
            bm.free()
        obj=bpy.data.objects.new(name,mesh)
        coll.objects.link(obj)
        if origin is not None:
            from mathutils import Matrix
            obj.location=origin
            mesh.transform(Matrix.Translation(-Vector(origin)))
        if bevel:
            mod=obj.modifiers.new("Worn edges","BEVEL")
            mod.width=bevel
            mod.segments=2
            mod.limit_method='ANGLE'
            mod.angle_limit=.57
            mod.harden_normals=True
            mod.use_clamp_overlap=False
        return obj


def light(coll,name,position,power,color,r=.10,kind="POINT",target=None,cone=.42):
    data=bpy.data.lights.new(name,kind)
    data.energy=power
    data.color=color
    if kind=="AREA":
        data.shape="DISK"
        data.size=r
    else:
        data.shadow_soft_size=r
    if kind=="SPOT":
        data.spot_size=cone
        data.spot_blend=.30
    obj=bpy.data.objects.new(name,data)
    coll.objects.link(obj)
    obj.location=position
    if target is not None:
        obj.rotation_euler=(Vector(target)-Vector(position)).to_track_quat("-Z","Y").to_euler()
    return obj

