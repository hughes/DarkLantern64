"""Bake sparse local lamp combinations for the Meridian Chamber's static vertices."""
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import tempfile

if __package__:
    from . import compile_level, cook_lighting
else:
    import compile_level, cook_lighting


ROOT = cook_lighting.ROOT
LAMPS = 12
FIRE = "body-prop-fire"
GLASS = "body-prop-amber"

# Each request is a gate state, a model and one or two possibly incident
# lamps. All other lamps stay at the authored intensity.
WORKER = r"""
#include "content_limits.h"
#include "static_lighting.h"
#include "meridian_archive.h"
#include "demo_level.h"
#include <stdio.h>
#include <string.h>

_Static_assert(DL_CHAMBER_LAMPS == 12, "Unexpected chamber lamp count");
int main(int argc,char **argv){
    DlLevel level=dl_demo_level;
    DlArchive state={0};
    if(argc<3 || level.model_count>DL_MAX_MODELS || !dl_archive_init(&state,&level))return 1;
    DlModelInstance models[DL_MAX_MODELS];
    memcpy(models,level.models,level.model_count*sizeof *models);
    level.models=models;
    FILE *file=fopen(argv[1],"wb");
    if(!file)return 2;
    static DlStaticLightingColor colors[DL_MAX_SCENE_TRIANGLES],original[DL_MAX_SCENE_TRIANGLES];
    int previous=-1;
    unsigned previous_open=0;
    for(int arg=2;arg<argc;++arg){
        int i;
        unsigned opened,a,b;
        if(sscanf(argv[arg],"%u,%d,%u,%u",&opened,&i,&a,&b)!=4 || opened>1 || i<0 || i>=level.model_count ||
           a>=DL_CHAMBER_LAMPS || b>DL_CHAMBER_LAMPS)return 3;
        const DlModelInstance *src=dl_demo_level.models+i;
        models[i]=*src;
        int triangles=level.meshes[src->mesh].index_count/3;
        if((i!=previous || opened!=previous_open) &&
           !dl_static_lighting_model(&dl_demo_level,i,opened,original,DL_MAX_SCENE_TRIANGLES))
            return 4;
        previous=i;
        previous_open=opened;
        bool fire=!strcmp(src->id,"body-prop-fire");
        bool glass=!strcmp(src->id,"body-prop-amber");
        uint8_t levels[DL_CHAMBER_LAMPS];
        memset(levels,4,sizeof levels);
        for(unsigned u=0;u<5;++u)for(unsigned v=0;v<(b==DL_CHAMBER_LAMPS?1u:5u);++v){
            levels[a]=u;
            if(b<DL_CHAMBER_LAMPS)levels[b]=v;
            if(!dl_chamber_set(&state,levels,true))return 5;
            /* For emitters the first axis always controls this fixture.
             * The glass and the solar core retain diffuse reflections. */
            if(fire || glass)for(int c=0;c<3;++c){
                models[i].emissive[c]=(src->emissive[c]*u+2)/4;
                if(fire && a!=0)models[i].color[c]=(src->color[c]*u+2)/4;
            }
            if(!dl_static_lighting_model(&level,i,opened,colors,DL_MAX_SCENE_TRIANGLES))return 6;
            if(fwrite(colors,sizeof *colors,triangles,file)!=(size_t)triangles)return 7;
        }
        if(memcmp(colors,original,triangles*sizeof *colors))return 8;
    }
    return fclose(file);
}
"""


def _bake(header, requests):
    compiler, env, _ = cook_lighting.host_compiler()
    src = ROOT / "src"
    with tempfile.TemporaryDirectory(prefix="archive-vertices-") as temp:
        work = Path(temp)
        (work / "demo_level.h").write_bytes(header)
        (work / "worker.c").write_text(WORKER, encoding="ascii")
        exe, output = work / "worker.exe", work / "vertices.bin"
        cook_lighting.run([compiler, *cook_lighting.FLAGS, "-I" + str(src), "-I" + str(work),
                           work / "worker.c", src / "game.c", src / "meridian_archive.c",
                           src / "lighting_policy.c", src / "static_lighting.c", "-lm", "-o", exe], env)
        cook_lighting.run([exe, output, *(f"{opened},{i},{a},{b}" for opened,i,a,b in requests)], env)
        return output.read_bytes()


def _owner(name, point, distances):
    if name not in (FIRE, GLASS):
        return None
    # All three candles on the high eastern rail share the gallery light,
    # even when the low pier light is closer to an individual wick.
    if name == FIRE and point[0] > 7 and point[1] > 3.6:
        return 3
    lamp = min(range(LAMPS), key=distances.__getitem__)
    if distances[lamp] > .6:
        raise ValueError(f"Unassigned chamber emitter at {point}")
    return lamp


def _positions(model, mesh, opened):
    transform = model["transform"]
    vertices = mesh["vertices"]
    if opened and model["kind"] == "door":
        # Match static_lighting.c's hinge after scaling, before XYZ rotation.
        sx,sy,sz = transform["scale"]
        hx = min(p[0] for p in vertices)*sx
        hz = (min(p[2] for p in vertices) + max(p[2] for p in vertices))*.5*sz
        vertices = [(hx + z*sz - hz, y*sy, hz - x*sx + hx) for x,y,z in vertices]
        transform = dict(transform, scale=[1,1,1])
    return [compile_level.transform_point(p, transform) for p in vertices]


def _requests(state, opened=False):
    """Bound the exact local axes using the same sphere radii as game.c."""
    lights = state["kinds"]["light"][:LAMPS]
    if [light["id"] for light in lights] != [f"candle-{i}" for i in range(LAMPS)]:
        raise ValueError("Unexpected Meridian lamp order")
    fire, = [i for i,m in enumerate(state["models"]) if m["id"] == FIRE]
    fire_mesh = state["meshes"][state["models"][fire]["model"]]
    rims = [0]*len(fire_mesh["vertices"])
    wicks = [0]*len(rims)
    requests = defaultdict(list)
    for i, model in enumerate(state["models"]):
        material = state["materials"][model["material"]]
        # The baked CI artwork has black albedo and a white modulation
        # constant. Its independently updated TLUT supplies all shading.
        if model["kind"] not in ("static", "loot", "control", "door") or not any(material["color"][:3]):
            continue
        mesh = state["meshes"][model["model"]]
        if mesh.get("animation"):
            continue
        sides = 2 if material.get("double_sided", True) else 1
        vertices = _positions(model, mesh, opened)
        axes, owners = [], []
        for point in vertices:
            distances = [math.dist(point, light["transform"]["position"]) for light in lights]
            owner = _owner(model["id"], point, distances)
            owners.append(owner)
            active = [] if owner is None else [owner]
            # The baker offsets a sample by 35 mm along either normal. Add
            # another millimetre to cover float rounding at the boundary.
            active.extend(j for j,d in enumerate(distances) if j != owner and d <= lights[j]["radius"]+.036)
            if len(active) > 2:
                raise ValueError(f"More than two local lamp axes on {model['id']} at {point}")
            axes.append(active)
        emitters = Counter()
        for start in range(0, len(mesh["indices"]), 3):
            face = mesh["indices"][start:start+3]
            owner = owners[face[0]]
            if owner is not None:
                if any(owners[v] != owner for v in face):
                    raise ValueError(f"Split emitter in {model['id']}")
                emitters[owner] += 1
            if i == fire and owner != 0:
                a,b,tip = sorted(face, key=lambda j: vertices[j][1])
                if not vertices[a][1] == vertices[b][1] < vertices[tip][1]:
                    raise ValueError("Expected upright chamber flame cones")
                rims[tip] = a+1
                wicks[tip] = owner
            for c,v in enumerate(face):
                if axes[v]:
                    a = axes[v][0]
                    b = axes[v][1] if len(axes[v]) == 2 else LAMPS
                    requests[i,a,b].extend(2*start+3*side+c for side in range(sides))
        if i == fire and (emitters != {0:16, 1:12, 3:12, 7:12, 11:12}
                          or Counter(j for j in wicks if j) != {1:3, 3:3, 7:3, 11:3}):
            raise ValueError("Expected the armillary core and four groups of three flames")
        if model["id"] == GLASS and emitters != {0:16, 2:12, 3:8, 4:8, 5:8, 6:8, 8:8, 9:8, 10:8}:
            raise ValueError("Expected the caps, surveyor's lantern and seven glass cages")
    return requests, fire, rims, wicks


def _compact(a, b, values):
    """Discard constant corners and collapse occluded or saturated axes."""
    if values == (values[0],)*len(values):
        return None
    if len(values) == 5:
        return (a, LAMPS), values
    if all(values[i] == values[5*(i//5)] for i in range(25)):
        return (a, LAMPS), values[::5]
    if values == values[:5]*5:
        return (b, LAMPS), values[:5]
    return (a, b), values


def write_header(generated_dir, path, metal_path=None):
    # The bundle's linked header declares the guard's arrays externally.
    # Recreate the self-contained header used by the regular lighting baker.
    source = ROOT / "content/meridian.json"
    data = json.loads(source.read_bytes())
    state = compile_level.validate(data, source.parent)
    state["renderer_source_sha256"] = compile_level.diagnostics.source_identity(data)
    header = compile_level.header(state["resolved_document"], state).encode()
    report = json.loads((Path(generated_dir) / "lighting_report.json").read_bytes())
    if cook_lighting.digest(header) != report["recipe"]["header_sha256"] or len(state["kinds"]["door"]) > 1:
        raise ValueError("Expected a matching Meridian lighting cook with at most one gate")
    has_gate = bool(state["kinds"]["door"])
    requests = {}
    for opened in range(2 if has_gate else 1):
        batch, fire, rims, wicks = _requests(state, opened)
        requests.update({(opened, *key): slots for key, slots in batch.items()})
    raw = _bake(header, requests)
    offset = 0
    lookup, colors, masks = {}, [], defaultdict(int)
    for (opened,i,a,b), slots in requests.items():
        model = state["models"][i]
        mesh = state["meshes"][model["model"]]
        stride = len(mesh["indices"])//3 * 24  # DlStaticLightingColor, both sides
        size = (5 if b == LAMPS else 25) * stride
        for slot in slots:
            first = offset + 4*slot
            values = tuple(raw[k:k+4] for k in range(first, first+size, stride))
            if i == fire and a != 0:
                # The flame tip meets the rim at zero power, forming a wax cap.
                off = len(values)//5
                values = (bytes((73,59,43,255)),)*off + values[off:]
            entry = _compact(a, b, values)
            if entry is None:
                continue
            axes, table = entry
            if table not in lookup:
                lookup[table] = len(colors)
                colors.extend(table)
            # Distant corners commonly have identical responses with the gate
            # open or closed. Share the color table and the slot in this case.
            masks[i, *axes, slot, lookup[table]] |= (1 << opened) if has_gate else 3
        offset += size
    refs = defaultdict(list)
    for (i,a,b,slot,table), mask in masks.items():
        refs[i,mask,a,b].append((slot,table))
    corners, groups = [], []
    for axes, changes in refs.items():
        groups.append((*axes, len(corners), len(changes)))
        corners.extend(changes)
    if offset != len(raw) or not corners or max(len(colors), len(corners)) > 65535:
        raise ValueError("Unexpected archive corner bake size")
    lines = ["/* Generated by tools/archive_vertices.py */", f"enum {{ ARCHIVE_FIRE = {fire} }};",
             "static const uint16_t archive_rims[] = {" + ",".join(map(str,rims)) + "};",
             "static const uint8_t archive_wick_lamp[] = {" + ",".join(map(str,wicks)) + "};"]
    for kind, name, rows in (("ArchiveGroup", "groups", groups), ("ArchiveCorner", "corners", corners),
                             ("color_t", "colors", colors)):
        alignment = "_Alignas(4) " if name == "colors" else ""
        lines.append(f"{alignment}static const {kind} archive_{name}[] = {{")
        lines.extend("    {" + ",".join(map(str, row)) + "}," for row in rows)
        lines.append("};")
    cook_lighting.atomic(Path(path), ("\n".join(lines) + "\n").encode("ascii"))
    if metal_path is not None:
        if __package__:
            from . import meridian_polish, meridian_finish
        else:
            import meridian_polish, meridian_finish
        metal=meridian_polish.geometry_header(state)+"\n"+meridian_finish.header()
        cook_lighting.atomic(Path(metal_path),metal.encode("ascii"))
