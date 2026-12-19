"""Export the opt-in Meridian Chamber fixture from Z-up metre geometry."""
import json
from math import cos, hypot, sin, tau
from collections import defaultdict
from pathlib import Path

if __package__:
    from . import compile_level, meridian_architecture, meridian_gate, meridian_props, meridian_surfaces
else:
    import compile_level, meridian_architecture, meridian_gate, meridian_props, meridian_surfaces

CONTENT = Path(__file__).resolve().parents[1]/"content"
WATCH_SPEED = .5625  # Two 60 cm steps in 64 frames at 30 Hz.


def game(point):
    x, y, z = point
    return [round(v, 6) or 0 for v in (x, z, -y)]


def transform(center=(0,0,0), yaw=0):
    return dict(position=game(center), rotation=[0,yaw,0], scale=[1,1,1])


def normals(points, indices):
    """Share lit corners within a material. Tiny3D can then reuse vertices."""
    sums = [[0.,0.,0.] for p in points]
    for face in indices:
        a,b,c = [points[i-1] for i in face]
        x,y,z = (b[i]-a[i] for i in range(3))
        u,v,w = (c[i]-a[i] for i in range(3))
        cross = (y*w-z*v, z*u-x*w, x*v-y*u)
        for i in face:
            for axis in range(3):
                sums[i-1][axis] += cross[axis]
    for n in sums:
        length = hypot(*n)
        yield tuple(round(x/length,6) for x in n) if length > 1e-9 else (0,1,0)


class Scene:
    def __init__(self):
        self.materials = {}
        self.faces = defaultdict(list)
        self.uv = defaultdict(list)
        self.entities = []
        self.assets = []
        self.leaves = {}

    def mat(self, name, color, glow=(0,0,0), double=False):
        if name in self.materials:
            raise ValueError(f"Duplicate material {name}")
        self.materials[name] = dict(id="mat-"+name, color=[*color,1],
                                    emissive=[round(v,6) for v in glow], double_sided=double)
        return name

    def collider(self, name, center, size):
        half = [abs(v)*.5 for v in game(size)]
        self.entities.append(dict(id=name, kind="static", transform=transform(center),
                                  collider=dict(shape="box", center=[0,0,0], half_size=half)))

    def tri(self, mat, a,b,c):
        self.faces[mat].append((a,b,c))

    def quad(self, mat, a,b,c,d):
        self.tri(mat,a,b,c)
        self.tri(mat,a,c,d)

    def box(self, mat, center, size):
        def corner(index):
            return tuple(c+(.5 if index & (1<<axis) else -.5)*s
                         for axis, (c,s) in enumerate(zip(center,size)))
        for face in ((0,2,3,1), (4,5,7,6), (0,1,5,4), (1,3,7,5), (3,2,6,7), (2,0,4,6)):
            self.quad(mat, *map(corner,face))

    def cylinder(self, mat, bottom, radius, height, sides=8, top=None, caps=True):
        x,y,z = bottom
        def ring(r, h):
            return [(x+r*cos(i*tau/sides), y+r*sin(i*tau/sides), h) for i in range(sides)]
        base, crown = ring(radius,z), ring(radius if top is None else top,z+height)
        for i in range(sides):
            self.quad(mat,base[i-1],base[i],crown[i],crown[i-1])
        if caps:
            for i in range(2,sides):
                self.tri(mat,base[0],base[i],base[i-1])
                self.tri(mat,crown[0],crown[i-1],crown[i])

    def receiver(self, patch):
        # Bake includes the final irradiance. White modulation leaves it intact.
        name = self.mat(patch.name, (0,0,0), (1,1,1))
        w,h = patch.size
        self.materials[name]["texture"] = dict(uri=f"meridian/{name}.png", width=w, height=h, format="CI8")
        if name in meridian_gate.PANELS:
            meridian_gate.split(self,patch,transform)
            return
        u,v = 1-1/w, 1/h
        self.uv[name] = [(0,v), (u,v), (u,1), (0,v), (u,1), (0,1)]
        self.quad(name,*patch.corners)

    def pier(self, name, facet, a,b,c,d):
        self.quad(name,a,b,c,d)
        u = (facet%2)*.484375
        for point, s in ((a,u),(b,u+.484375),(c,u+.484375),(a,u),(c,u+.484375),(d,u)):
            self.uv[name].append((s,round(1/64+(63/64)*point[2]/5.17,6)))

    def export_meshes(self):
        for name, faces in self.faces.items():
            vertices = {}
            indices = []
            uv = iter(self.uv.get(name,[]))
            for tri in faces:
                idx = [vertices.setdefault((tuple(game(p)),next(uv,None)),len(vertices)+1) for p in tri]
                if len(set(idx)) != 3:
                    raise ValueError(f"Collapsed face in {name}")
                indices.append(idx)
            points = [p for p,_ in vertices]
            lines = [f"v {x} {y} {z}" for x,y,z in points]
            if name in self.uv:
                lines.extend(f"vt {u} {v}" for _,(u,v) in vertices)
            lines.extend(f"vn {x} {y} {z}" for x,y,z in normals(points,indices))
            for face in indices:
                lines.append("f "+" ".join(f"{i}/{i}/{i}" if name in self.uv else f"{i}//{i}" for i in face))
            uri = f"meridian/{name}.obj"
            self.assets.append(dict(id="mesh-"+name,uri=uri))
            if name not in self.leaves:
                self.entities.append(dict(id="body-"+name,kind="static",model="mesh-"+name,
                                          material="mat-"+name,transform=transform()))
            yield uri, "\n".join(lines)+"\n"

    def loot(self):
        name = self.mat("loot",(1,1,1),(.35,.29,.19))
        self.materials[name]["texture"] = dict(uri="assets/loot/mat-loot-atlas.png", width=32, height=32, format="CI8")
        for item, center, value in (("goblet",(-6.20,0,.85),50), ("jewel",(6.46,6.45,4.48),125),
                                    ("purse",(1.18,7.72,.56),25)):
            self.assets.append(dict(id="mesh-"+item,uri=f"assets/loot/loot-{item}.obj"))
            self.entities.append(dict(id=item,kind="loot",value=value,loot_highlight=True,
                                      interaction_radius=1.9,model="mesh-"+item,material="mat-loot",
                                      transform=transform(center)))

    def patrol(self):
        # Start on the west side, walking away from the entrance. The clipped
        # corners leave room for the lantern between the plinth and the piers.
        points = [(-2.1,-2.45,0), (-2.1,3.5,0), (-1.16,4.55,0), (1.16,4.55,0),
                  (2.1,3.5,0), (2.1,-2.45,0), (1.16,-3.5,0), (-1.16,-3.5,0)]
        route = []
        for i, point in enumerate(points):
            route.append(f"watch-{i}")
            self.entities.append(dict(id=route[-1],kind="waypoint",transform=transform(point)))
        self.entities.append(dict(id="meridian-watchman",kind="guard",model="mesh-guard",
                                  material="mat-guard",transform=transform(points[0],180),
                                  enemy_type="watchman",behavior="patrol",patrol=route,
                                  speed=WATCH_SPEED,sight_range=4.25,hearing_range=4.25))

    def lighting(self):
        lamps = [(0,1.2,1.88), (-6.27,.74,1.35), (5.47,-6.68,.38), (7.32,7.97,5.12)]
        for sign in (-1,1):
            lamps.extend(((sign*3.14,-9,2.84),(sign*3.14,-3,2.62),
                          (sign*4.25,1.90,2.68),(sign*2.39,7.44,2.5)))
        for i,p in enumerate(lamps):
            self.entities.append(dict(id=f"candle-{i}",kind="light",transform=transform(p),
                                      color=[1,.39,.105],radius=3.6,intensity=2.35))
        self.entities.append(dict(id="rose-light",kind="light",transform=transform((-3.35,-.2,1.8)),
                                  color=[.32,.6,1],radius=4.4,intensity=1.85))
        self.entities.append(dict(id="vestibule-light",kind="light",transform=transform(meridian_gate.PENDANT),
                                  color=[.34,.68,1],radius=5.2,intensity=4))


def generate():
    scene = Scene()
    for patch in meridian_surfaces.receivers():
        scene.receiver(patch)
    meridian_architecture.build(scene)
    meridian_props.build(scene)
    meridian_gate.vestibule(scene)
    meshes = dict(scene.export_meshes())
    scene.loot()
    for pieces in scene.leaves.values():
        scene.entities.extend(pieces)
    scene.patrol()
    scene.lighting()
    scene.entities.append(dict(id="arrival",kind="spawn",transform=transform((0,-8.78,0),180)))
    # Keep distance fog outside this enclosed hall. The mapped surfaces
    # already include distance shading, so static corner colors stay resident.
    environment = dict(ambient=[.063,.085,.146],moon_direction=[.29,.54,-.79],moon_color=[.35,.58,1],
                       moon_intensity=.24,fog_color=[.035,.054,.11],fog_near=32,fog_far=40,
                       sky_top=[.009,.017,.04],sky_bottom=[.022,.034,.057],exposure=1)
    # First two captures differ only in the motes switch. Third advances the clock.
    rays = dict(position=[3.35,0,2.09],yaw=220,pitch=13)
    views = [dict(id="clear",**rays,animation_time=2),dict(id="rays",**rays,animation_time=2),
             dict(id="drift",**rays,animation_time=4),
             dict(id="nave",position=[0,0,8.78],yaw=180,pitch=12),
             dict(id="gate",position=[2.62,0,-1.02],yaw=201,pitch=21),
             dict(id="gallery",position=[4.92,3.6,-5.35],yaw=303,pitch=-20),
             dict(id="archive",position=[-4.62,0,1.61],yaw=223,pitch=-9),
             dict(id="return",position=[-1.39,0,-5.58],yaw=16,pitch=7)]
    starts = [{k:v for k,v in view.items() if k != "animation_time"} for view in views[1:2]+views[3:]]
    starts.append(dict(id="threshold",position=[0,.54,-8.10],yaw=180,pitch=8))
    data = dict(version=2,title="DarkLantern64 - Meridian Chamber",environment=environment,
                views=views,test_starts=starts,assets=scene.assets,asset_packs=["assets/guard/pack.json"],
                materials=list(scene.materials.values()),entities=scene.entities)
    return data, meshes


if __name__ == "__main__":
    data, meshes = generate()
    for uri, obj in meshes.items():
        (CONTENT/uri).write_text(obj, encoding="ascii", newline="\n")
    state = compile_level.validate(data, CONTENT)
    (CONTENT/"meridian.json").write_text(json.dumps(data,indent=2)+"\n", encoding="ascii", newline="\n")
    print(f"Meridian: {len(state['models'])} models, {len(state['textures'])} textures, "
          f"{len(state['colliders'])} collision boxes")
