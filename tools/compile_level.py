#!/usr/bin/env python3
"""Cook version-2, freely placed 3D content to the N64 and LightEngine.

Canonical JSON contains assets (stable id + relative OBJ uri), materials (id +
RGBA floats), and entities (id, kind, transform). Transform uses XYZ metres,
Euler XYZ degrees, positive XYZ scale: scale -> Rx -> Ry -> Rz -> translation.
An optional model/material references reusable geometry. Optional upright box
colliders have local center/half_size. They follow the same translation, yaw,
and scale. There is no gameplay grid. OBJ polygons are triangulated on import.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import time

try:
    from character_assets import load_character, emit_c as character_c, joint_meshes
except ModuleNotFoundError:
    from tools.character_assets import load_character, emit_c as character_c, joint_meshes

try:
    from cook_textures import prepare_texture, validate_texture, texture_memory_summary
    from cook_lighting import prepare_lighting
    from cook_identity import recipe_sources
    from asset_pack import resolve_asset_packs, validate_surface
    from content_profile import content_limits, is_study, is_streamed, STUDY_PLAY_REASON, STREAM_PLAY_REASON
    import cook_diagnostics as diagnostics
except ModuleNotFoundError:
    from tools.cook_textures import prepare_texture, validate_texture, texture_memory_summary
    from tools.cook_lighting import prepare_lighting
    from tools.cook_identity import recipe_sources
    from tools.asset_pack import resolve_asset_packs, validate_surface
    from tools.content_profile import content_limits, is_study, is_streamed, STUDY_PLAY_REASON, STREAM_PLAY_REASON
    from tools import cook_diagnostics as diagnostics

ROOT = Path(__file__).resolve().parents[1]
KINDS = {"static", "spawn", "guard", "waypoint", "door", "control", "objective", "light", "loot"}
ROLES = {"guard":"DL_MODEL_GUARD", "door":"DL_MODEL_DOOR", "control":"DL_MODEL_CONTROL", "objective":"DL_MODEL_OBJECTIVE", "loot":"DL_MODEL_LOOT"}
ENEMY_TYPES_PATH = ROOT/"src/enemy_types.def"
CONTENT_LIMITS_PATH = ROOT/"src/content_limits.h"
LIMITS = {name: int(re.search(r"^#define " + macro + r" (\d+)$", CONTENT_LIMITS_PATH.read_text(), re.MULTILINE)[1])
          for name, macro in (("mesh_vertices", "DL_MAX_MESH_VERTICES"),
                              ("scene_vertices", "DL_MAX_SCENE_VERTICES"),
                              ("scene_triangles", "DL_MAX_SCENE_TRIANGLES"), ("models", "DL_MAX_MODELS"))}
MAX_ENEMIES = 16
MAX_TEST_STARTS = 16


class ContentError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ContentError(message)


def number(value, label, minimum=None, maximum=None):
    require(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value),
            f"{label}: expected a finite number")
    require(minimum is None or value >= minimum, f"{label}: below minimum {minimum}")
    require(maximum is None or value <= maximum, f"{label}: above maximum {maximum}")
    return float(value)


def vector(value, label, minimum=-1024, maximum=1024, size=3):
    require(isinstance(value, list) and len(value) == size, f"{label}: expected {size} numbers")
    return [number(v, f"{label}[{i}]", minimum, maximum) for i,v in enumerate(value)]


def identifier(value, label):
    require(isinstance(value,str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", value),
            f"{label}: expected a stable ASCII identifier")
    return value


def read_enemy_types(path=None):
    """Read the deliberately small C X-macro catalog without executing code."""
    path = Path(path or ENEMY_TYPES_PATH)
    numeric = r"([0-9]+(?:\.[0-9]*)?(?:[eE][+-]?[0-9]+)?[fF]?)"
    row = re.compile(r'DL_ENEMY_TYPE\(\s*([A-Z][A-Z0-9_]*)\s*,\s*"([A-Za-z][A-Za-z0-9_-]{0,63})"\s*,\s*"([^"\\]+)"\s*,\s*'+
                     numeric+r"\s*,\s*"+numeric+r"\s*,\s*"+numeric+r"\s*\)")
    result, symbols = [], set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.partition("//")[0].strip()
        if not line: continue
        label = f"{path.name}:{line_number}"
        match = row.fullmatch(line)
        require(match is not None, label+": expected DL_ENEMY_TYPE(symbol, \"id\", \"label\", speed, sight_range, hearing_range)")
        symbol, ident, display, speed, sight, hearing = match.groups()
        require(symbol not in symbols and all(t["id"] != ident for t in result), label+": duplicate enemy type symbol or ID")
        require(0 < len(display) <= 80 and all(32 <= ord(c) < 127 for c in display), label+": label must contain 1-80 printable ASCII characters")
        symbols.add(symbol)
        result.append({"symbol":symbol, "id":ident, "label":display,
                       "speed":number(float(speed.rstrip("fF")), label+".speed", .05, 4),
                       "sight_range":number(float(sight.rstrip("fF")), label+".sight_range", .1, 128),
                       "hearing_range":number(float(hearing.rstrip("fF")), label+".hearing_range", .1, 128)})
    require(1 <= len(result) <= 32, f"{path.name}: expected 1-32 enemy types")
    require(any(t["id"] == "watchman" for t in result), f"{path.name}: default enemy type watchman is required")
    return result


def rotate(point, degrees):
    x,y,z = point
    a,b,c = map(math.radians, degrees)
    y,z = math.cos(a)*y-math.sin(a)*z, math.sin(a)*y+math.cos(a)*z
    x,z = math.cos(b)*x+math.sin(b)*z, -math.sin(b)*x+math.cos(b)*z
    x,y = math.cos(c)*x-math.sin(c)*y, math.sin(c)*x+math.cos(c)*y
    return [x,y,z]


def transform_point(point, transform):
    p = rotate([point[i]*transform["scale"][i] for i in range(3)], transform["rotation"])
    return [p[i]+transform["position"][i] for i in range(3)]


def quaternion(degrees):
    x,y,z = [math.radians(v)/2 for v in degrees]
    cx,cy,cz,sx,sy,sz = math.cos(x),math.cos(y),math.cos(z),math.sin(x),math.sin(y),math.sin(z)
    return [cx*cy*cz+sx*sy*sz, sx*cy*cz-cx*sy*sz, cx*sy*cz+sx*cy*sz, cx*cy*sz-sx*sy*cz]


def read_obj(path, textured=False, *, inspect_uvs=False):
    require(path.stat().st_size <= 8*1024*1024, f"{path.name}: OBJ exceeds 8 MiB source limit")
    vertices, texcoords, source_normals, corners = [], [], [], []

    def scalar(token, label):
        try:
            value = float(token)
        except ValueError as error:
            raise ContentError(f"{label}: expected a finite number") from error
        return number(value, label)

    def index(token, count, label):
        require(re.fullmatch(r"[+-]?[0-9]+", token) is not None, f"{label}: malformed index")
        try:
            raw = int(token)
        except ValueError as error:
            raise ContentError(f"{label}: malformed index") from error
        resolved = raw - 1 if raw > 0 else count + raw
        require(raw != 0 and 0 <= resolved < count, f"{label}: invalid index {raw}")
        return resolved

    for line_number,line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        fields = line.partition("#")[0].split()
        if not fields: continue
        label = f"{path.name}:{line_number}"
        if fields[0] == "v":
            require(len(fields) in (4,5), f"{label}: vertex must contain XYZ")
            vertex = vector([scalar(v,label) for v in fields[1:4]],label)
            require(len(fields)==4 or scalar(fields[4],label)==1, f"{label}: homogeneous vertex w must be 1")
            vertices.append(vertex)
        elif fields[0] == "vt":
            require(3 <= len(fields) <= 4, f"{label}: texture coordinate must contain UV")
            texcoords.append(vector([scalar(v,label+".uv") for v in fields[1:3]], label+".uv", -1024, 1024, 2))
            if len(fields) == 4:
                scalar(fields[3], label+".uv")
        elif fields[0] == "vn":
            require(len(fields) == 4, f"{label}: normal must contain XYZ")
            normal = [scalar(v,label+".normal") for v in fields[1:]]
            # Scale first so any finite, nonzero input normal can be normalized
            # without overflowing or underflowing its squared length.
            magnitude = max(abs(v) for v in normal)
            require(magnitude > 0, f"{label}: normal must not be zero")
            scaled = [v / magnitude for v in normal]
            length = math.sqrt(sum(v*v for v in scaled))
            source_normals.append([v / length for v in scaled])
        elif fields[0] == "f":
            require(3 <= len(fields)-1 <= 64, f"{label}: face needs 3-64 corners")
            face = []
            for ref in fields[1:]:
                parts = ref.split("/")
                require(1 <= len(parts) <= 3 and parts[0] and
                        (len(parts) != 2 or parts[1]) and (len(parts) != 3 or parts[2]),
                        f"{label}: malformed face corner {ref!r}")
                vertex_index = index(parts[0], len(vertices), label+" vertex")
                uv_index = index(parts[1], len(texcoords), label+" texture coordinate") if len(parts) >= 2 and parts[1] else None
                normal_index = index(parts[2], len(source_normals), label+" normal") if len(parts) == 3 else None
                if textured:
                    require(uv_index is not None, f"{label}: textured faces require a vt index on every corner")
                face.append((vertex_index, uv_index, normal_index))
            # Fan triangulation is deterministic for the convex blockout faces.
            # Reject concave polygons instead of silently producing bad geometry.
            origin = vertices[face[0][0]]
            normal = None
            for i in range(1,len(face)-1):
                a,b = vertices[face[i][0]],vertices[face[i+1][0]]
                u,v = [a[j]-origin[j] for j in range(3)],[b[j]-origin[j] for j in range(3)]
                cross = [u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
                require(sum(c*c for c in cross) > 1e-12, f"{label}: degenerate face")
                if normal is None: normal=cross
                require(sum(normal[j]*cross[j] for j in range(3)) > 0, f"{label}: triangulate concave face in modeling tool")
                corners.extend((face[0],face[i],face[i+1]))
    if source_normals:
        require(all(corner[2] is not None for corner in corners),
                f"{path.name}: meshes with vn normals require a normal index on every face corner")
    indices, seam_vertices, seam_uvs, seam_normals, seam_indices = [], [], [], [], {}
    if textured or source_normals:
        for vertex_index, uv_index, normal_index in corners:
            key = (vertex_index, uv_index if textured else None, normal_index)
            if key not in seam_indices:
                seam_indices[key] = len(seam_vertices)
                seam_vertices.append(vertices[vertex_index])
                if textured:
                    # OBJ V grows upward; glTF and RDP image data grow down.
                    seam_uvs.append([texcoords[uv_index][0], 1-texcoords[uv_index][1]])
                if source_normals:
                    seam_normals.append(source_normals[normal_index])
            indices.append(seam_indices[key])
        vertices = seam_vertices
    else:
        # Keep legacy, untextured flat meshes' source vertex ordering exactly.
        indices = [corner[0] for corner in corners]
    require(3 <= len(vertices) <= LIMITS["mesh_vertices"], f"{path.name}: expected 3-{LIMITS['mesh_vertices']} vertices")
    require(indices and len(indices)//3 <= LIMITS["scene_triangles"], f"{path.name}: expected 1-{LIMITS['scene_triangles']} triangles")
    result = {"vertices":vertices,"indices":indices}
    # Dormant UVs are intentionally omitted from untextured ROM geometry.
    # The editor still needs to know which meshes can accept a texture.
    if inspect_uvs: result["supports_uvs"] = all(c[1] is not None for c in corners)
    if textured: result["uvs"] = seam_uvs
    if source_normals: result["normals"] = seam_normals
    return result


def quantize_normal(normal):
    """Map normalized source normals to the three-byte DlNormal runtime ABI."""
    return [max(-127, min(127, round(component * 127))) for component in normal]


def collider(entity):
    local,t = entity["collider"],entity["transform"]
    return {"id":entity["id"], "center":transform_point(local["center"],t),
            "half_size":[local["half_size"][i]*t["scale"][i] for i in range(3)],
            "yaw":math.radians(t["rotation"][1]), "door":entity["kind"]=="door"}


def floor_float32(value):
    """Round one target arithmetic result, including overflow, as a C float."""
    try:
        return struct.unpack('>f', struct.pack('>f', value))[0]
    except OverflowError:
        return math.copysign(math.inf, value)


def validate_floor_vertices(points, label, *, target_float=False):
    # Rounding only the input vertices is insufficient for a thin footprint:
    # the target's products/subtractions can cancel differently from doubles.
    cast = floor_float32 if target_float else float
    a, b, c = [[cast(value) for value in point] for point in points]
    bx, bz, by = cast(b[0]-a[0]), cast(b[2]-a[2]), cast(b[1]-a[1])
    cx, cz, cy = cast(c[0]-a[0]), cast(c[2]-a[2]), cast(c[1]-a[1])
    determinant = cast(cast(bx*cz)-cast(bz*cx))
    require(math.isfinite(determinant) and abs(determinant) > cast(1e-8), label+': degenerate or vertical floor footprint')
    gx = cast(cast(cast(by*cz)-cast(bz*cy))/determinant)
    gz = cast(cast(cast(bx*cy)-cast(by*cx))/determinant)
    grade = cast(cast(gx*gx)+cast(gz*gz))
    require(math.isfinite(gx) and math.isfinite(gz) and grade <= cast(1.000001),
            label+': floor grade exceeds supported 45 degrees')


def floor_triangle(entity):
    """Evaluate one exact triangular floor; its footprint is never a hull box."""
    label = entity['id'] + '.floor'
    local = entity['floor']
    require(isinstance(local, dict) and set(local) == {'vertices'}, label+': expected vertices only')
    vertices = local['vertices']
    require(isinstance(vertices, list) and len(vertices) == 3, label+': expected three XYZ vertices')
    for point in vertices:
        vector(point, label+'.vertex')
    points = [transform_point(point, entity['transform']) for point in vertices]
    for point in points:
        vector(point, label+'.world_vertex')
    validate_floor_vertices(points, label)
    # Resident C arrays and Native Play packets use binary32 world positions.
    # Reject a plane that loses usable support at that precision before Save.
    target = [[struct.unpack('>f', struct.pack('>f', v))[0] for v in point] for point in points]
    validate_floor_vertices(target, label+' at target float precision', target_float=True)
    return {'id': entity['id'], 'vertices': points}


def floor_height(position, floor):
    a, b, c = floor['vertices']
    bx,bz,cx,cz = b[0]-a[0],b[2]-a[2],c[0]-a[0],c[2]-a[2]
    px,pz = position[0]-a[0],position[2]-a[2]
    determinant = bx*cz-bz*cx
    u,v = (px*cz-pz*cx)/determinant,(bx*pz-bz*px)/determinant
    if u < -1e-6 or v < -1e-6 or u+v > 1.000001:
        return None
    return a[1]+u*(b[1]-a[1])+v*(c[1]-a[1])


def local_xz(point, box):
    x,z = point[0]-box["center"][0],point[2]-box["center"][2]
    c,s = math.cos(box["yaw"]),math.sin(box["yaw"])
    return c*x-s*z,s*x+c*z


def validate_actor_placement(position, boxes, label, radius=.18, height=1.65, door_open=False, floors=()):
    supported = False
    for box in boxes:
        if door_open and box["door"]: continue
        x,z=local_xz(position,box); hx,hy,hz=box["half_size"]; cy=box["center"][1]
        near=(max(abs(x)-hx,0)**2+max(abs(z)-hz,0)**2)<radius**2
        require(not(near and position[1]+height>cy-hy+.001 and position[1]<cy+hy-.001),
                f"{label}: actor placement intersects collider {box['id']}")
        if abs(x)<=hx and abs(z)<=hz and 0<=position[1]-(cy+hy)<.29: supported=True
    for floor in floors:
        plane = floor_height(position, floor)
        if plane is None:
            continue
        require(not(position[1] < plane-.001 and position[1]+height > plane+.001),
                f"{label}: actor placement intersects floor {floor['id']}")
        if -.001 <= position[1]-plane < .29:
            supported=True
    require(supported,f"{label}: actor needs a supporting surface within step height")


def validate_test_starts(data, boxes, *, validate_placement=True, floors=()):
    starts = data.get("test_starts", [])
    require(isinstance(starts, list) and len(starts) <= MAX_TEST_STARTS,
            f"test_starts: expected 0-{MAX_TEST_STARTS} authored starts")
    result, seen = [], {"default"}
    fields = {"id", "label", "position", "yaw", "pitch", "door_open", "crouched"}
    for index, start in enumerate(starts):
        label = f"test_starts[{index}]"
        require(isinstance(start, dict), label+": expected an object")
        require(not (set(start) - fields), label+": unknown fields "+", ".join(sorted(set(start) - fields)))
        ident = identifier(start.get("id"), label+".id")
        require(ident.casefold() not in seen, label+".id: duplicate or reserved ID (case-insensitive; 'default' is the ordinary spawn)")
        seen.add(ident.casefold())
        display = start.get("label", ident)
        require(isinstance(display,str) and 0 < len(display) <= 80 and all(32 <= ord(c) < 127 for c in display),
                label+".label: expected 1-80 printable ASCII characters")
        position = vector(start.get("position"), label+".position")
        yaw = number(start.get("yaw"), label+".yaw", -3600, 3600)
        pitch = number(start.get("pitch"), label+".pitch", -math.degrees(1.35), math.degrees(1.35))
        for field in ("door_open", "crouched"):
            require(type(start.get(field, False)) is bool, label+"."+field+": expected a boolean")
        door_open, crouched = start.get("door_open", False), start.get("crouched", False)
        if validate_placement:
            validate_actor_placement(position, boxes, label+" ("+ident+")", height=.95 if crouched else 1.65, door_open=door_open, floors=floors)
        result.append({"id":ident, "label":display, "position":position, "yaw":yaw, "pitch":pitch,
                       "door_open":door_open, "crouched":crouched})
    return result


PROJECTOR_DEFAULTS = dict(pattern="rose", color=[.63, .77, 1.0], width=3.5, height=5,
                          intensity=1, shaft=.45, dust=.35, shadow=.72, softness=.65)


def validate_projectors(data, materials, unique):
    rows = data.get("projectors", [])
    require(isinstance(rows, list) and len(rows) <= 4, "projectors: expected at most four projected lights")
    if rows:
        require(not is_streamed(data) and not is_study(data), "projectors require a resident level")
        require(isinstance(data.get("environment"), dict), "projectors require a night environment")
    result = []
    for row in rows:
        name = unique(row, "projector")
        unknown = row.keys() - PROJECTOR_DEFAULTS.keys() - {"id", "position", "target", "texture", "open_intensity"}
        require(not unknown, f"{name}: unknown projector properties {sorted(unknown)}")
        light = {**PROJECTOR_DEFAULTS, **row}
        source = vector(light.get("position"), name+".position")
        target = vector(light.get("target"), name+".target")
        require(source[1] > target[1]+.25, f"{name}: source must be more than 0.25 m above the receiving floor")
        vector(light["color"], name+".color", 0, 1)
        for key in ("width", "height"):
            number(light[key], name+"."+key, .25, 32)
        for key in ("intensity", "open_intensity"):
            number(light.get(key, light["intensity"]), name+"."+key, 0, 4)
        for key in ("shaft", "dust", "shadow", "softness"):
            number(light[key], name+"."+key, 0, 1)
        require(light["pattern"] in ("clear", "rose", "lattice", "material"), f"{name}: unknown window pattern")
        if light["pattern"] == "material":
            texture = identifier(light.get("texture"), name+".texture")
            require("texture" in materials.get(texture, {}), f"{name}: choose a textured material for the window")
        else:
            require("texture" not in light, f"{name}: texture requires the material pattern")
        result.append(light)
    return result


def projector_mask(light, materials, source_dir):
    """Row zero is the near edge of the footprint. Opaque dark leading attenuates the beam."""
    if light["pattern"] == "clear":
        return None
    if light["pattern"] == "material":
        from PIL import Image
        # Already validated and tracked as a material dependency. Preserve
        # the full source color before the ordinary N64 palette reduction.
        path = source_dir / materials[light["texture"]]["texture"]["uri"]
        with Image.open(path) as image:
            tile = image.convert("RGBA").resize((32, 32), Image.Resampling.LANCZOS)
        # Black leading transmits no light. Give it zero coverage so it
        # leaves existing floor lighting intact, like the procedural masks.
        return [(r >> 3) << 11 | (g >> 3) << 6 | (b >> 3) << 1 | 1
                if a >= 128 and max(r, g, b) >= 8 else 0 for r, g, b, a in tile.getdata()]

    def pane(x, y):
        # Ivory bosses, gold tracery and alternating cobalt/violet panes.
        if light["pattern"] == "lattice":
            if abs(x) + abs(y)*.32 > 1:
                return 0
            if min(abs((q*2+.5) % 1 - .5) for q in (x-y, x+y)) < .085:
                return 0
            return 0xAAF9 if x*y < 0 else 0xFFB5
        r = math.hypot(x, y)
        if r >= .98 or .82 < r < .87 or .22 < r < .28:
            return 0
        if r <= .22:
            return 0xFFF5
        sector = (math.atan2(y,x) / math.pi + 1)*6
        if abs(sector - round(sector))*r < .05:
            return 0
        if r >= .87 or (r < .46 and int(sector) % 3 == 0):
            return 0xFDD5
        return 0x76FF if int(sector) % 2 else 0xB47F
    return [pane((i-15.5)/16, (j-15.5)/16) for j in range(32) for i in range(32)]


def validate(data, source_dir=None, *, authoring=False, streaming=False):
    source_dir = Path(source_dir or ROOT/"content").resolve()
    enemy_types = read_enemy_types()
    enemy_type_map = {t["id"]:t for t in enemy_types}
    require(isinstance(data,dict) and type(data.get("version")) is int and data["version"]==2,
            "version: expected 2 (3D model scene)")
    try:
        limits = content_limits(data, LIMITS, authoring=authoring, streaming=streaming)
    except ValueError as error:
        raise ContentError(str(error)) from error
    study = is_study(data)
    require("grid" not in data, "grid: version 2 has no authoritative tile grid")
    try:
        data, resolved_catalog, pack_dependencies = resolve_asset_packs(data, source_dir, authoring=authoring, streaming=streaming)
    except ValueError as error:
        raise ContentError(str(error)) from error
    defaults_by_type = {}
    for prefab in resolved_catalog["prefabs"]:
        if "enemy_type" not in prefab:
            continue
        enemy_type = prefab["enemy_type"]
        require(enemy_type in enemy_type_map, f"{prefab['id']}: unknown prefab enemy_type {enemy_type}")
        require(enemy_type not in defaults_by_type, f"Multiple visual prefabs define enemy_type {enemy_type}")
        defaults_by_type[enemy_type] = prefab["id"]
        enemy_type_map[enemy_type]["visual_prefab"] = prefab["id"]
    require(isinstance(data.get("title"),str) and 0<len(data["title"])<=120 and
            all(32<=ord(c)<127 for c in data["title"]), "title: expected 1-120 printable ASCII characters")
    assets, materials, entities = data.get("assets"),data.get("materials"),data.get("entities")
    settings = data.get("render_settings", {})
    require(isinstance(settings, dict) and set(settings) <= {"hardware_aa"},
            "render_settings: expected an object with optional hardware_aa")
    require(type(settings.get("hardware_aa", False)) is bool, "render_settings.hardware_aa: expected a boolean")
    # Several linked packs can supply one mesh per placed model. The render
    # instance and vertex limits below still bound actual scene memory/work.
    require(isinstance(assets,list) and 1<=len(assets)<=limits["models"],
            f"assets: expected 1-{limits['models']} assets")
    require(isinstance(materials,list) and 1<=len(materials)<=limits['materials'],
            f"materials: expected 1-{limits['materials']} materials")
    require(isinstance(entities,list) and 1<=len(entities)<=limits['entities'],
            f"entities: expected 1-{limits['entities']} objects")
    seen, meshes, dependencies, mesh_paths, characters = set(),{},list(pack_dependencies),{},{}
    textures, texture_artifacts, texture_indices = [], {}, {}
    environment = data.get("environment")
    if environment is not None:
        require(isinstance(environment, dict), "environment: expected an object")
        for field in ("ambient", "moon_color", "fog_color", "sky_top", "sky_bottom"):
            vector(environment.get(field), "environment."+field, 0, 1)
        direction = vector(environment.get("moon_direction"), "environment.moon_direction", -1, 1)
        require(sum(v*v for v in direction) > .0001, "environment.moon_direction: direction must not be zero")
        number(environment.get("moon_intensity"), "environment.moon_intensity", 0, 16)
        number(environment.get("fog_near"), "environment.fog_near", 0, 1024)
        number(environment.get("fog_far"), "environment.fog_far", 0, 1024)
        require(environment["fog_far"] > environment["fog_near"], "environment.fog_far: must exceed fog_near")
        number(environment.get("exposure"), "environment.exposure", .05, 8)
    def unique(item, label):
        require(isinstance(item,dict),f"{label}: expected an object")
        ident=identifier(item.get("id"),label+".id")
        require(ident not in seen,f"{ident}: duplicate ID")
        seen.add(ident)
        return ident
    for asset in assets:
        ident=unique(asset,"asset")
        if asset.get("type") == "primitive":
            require(asset.get("shape") == "box", f"{ident}.shape: supported primitive is box")
            try:
                from blockout import box_mesh
            except ModuleNotFoundError:
                from tools.blockout import box_mesh
            meshes[ident]=box_mesh()
            dependencies.append(("code:tools/blockout.py", Path(__file__).with_name("blockout.py")))
            continue
        uri=asset.get("uri")
        character = asset.get("type") == "character"
        require(asset.get("type", "mesh") in ("mesh", "character"), f"{ident}.type: expected mesh or character")
        require(isinstance(uri,str) and Path(uri).suffix.lower()==(".json" if character else ".obj"),
                f"{ident}.uri: expected a relative {'character JSON' if character else 'OBJ'} path")
        path=(source_dir/uri).resolve()
        require(path.is_relative_to(source_dir) and path.is_file(),f"{ident}.uri: missing model or path outside content directory")
        if character:
            try:
                characters[ident] = load_character(path)
            except ValueError as error:
                raise ContentError(f"{ident}: {error}") from error
            meshes[ident] = characters[ident]["mesh"]
        else:
            meshes[ident]=read_obj(path, inspect_uvs=authoring)
        require(len(meshes[ident]["vertices"]) <= LIMITS["mesh_vertices"],
                f"{ident}: maximum {LIMITS['mesh_vertices']} vertices per mesh")
        mesh_paths[ident]=path
        dependencies.append((uri,path))
    material_map={}
    for material in materials:
        ident=unique(material,"material")
        try:
            validate_surface(material)
        except ValueError as error:
            raise ContentError(str(error)) from error
        vector(material.get("color"),ident+".color",0,1,4)
        vector(material.get("emissive", [0,0,0]), ident+".emissive", 0, 1)
        require(type(material.get("double_sided", True)) is bool,
                ident+".double_sided: expected a boolean")
        if "texture" in material:
            try:
                path = validate_texture(material["texture"], source_dir, ident+".texture")
            except ValueError as error:
                raise ContentError(str(error)) from error
            dependencies.append((material["texture"]["uri"], path))
        material_map[ident]=material
    projectors = validate_projectors(data, material_map, unique)
    masks = [projector_mask(p, material_map, source_dir) for p in projectors]
    by_id, kinds = {},{kind:[] for kind in KINDS}
    for e in entities:
        eid=unique(e,"entity"); kind=e.get("kind")
        require(isinstance(kind,str) and kind in KINDS,f"{eid}: unknown kind")
        t=e.get("transform")
        require(isinstance(t,dict),f"{eid}.transform: required")
        vector(t.get("position"),eid+".position")
        vector(t.get("rotation"),eid+".rotation",-3600,3600)
        vector(t.get("scale"),eid+".scale",.001,1024)
        if "model" in e:
            require(e["model"] in meshes,f"{eid}.model: unknown model reference")
            require(e.get("material") in material_map,f"{eid}.material: unknown material reference")
            for v in meshes[e["model"]]["vertices"]:
                vector(transform_point(v,t),eid+".world_vertex")
        if kind in ("guard","door","control","loot") or (kind=="objective" and not e.get("zone",False)):
            require("model" in e,f"{eid}: rendered {kind} requires a model")
        if kind == "static":
            require("model" in e or "collider" in e or "floor" in e,
                    f"{eid}: static object requires a model or collision proxy")
            require("model" in e or "material" not in e,
                    f"{eid}: a collision-only proxy has no material")
        if "loot_highlight" in e:
            require(type(e["loot_highlight"]) is bool, f"{eid}.loot_highlight: expected a boolean")
            require(kind in ("static","loot") and "model" in e,
                    f"{eid}.loot_highlight: only rendered static models support this presentation hint")
        if "collider" in e:
            proxy=e["collider"]
            require(isinstance(proxy,dict) and proxy.get("shape")=="box",f"{eid}.collider: expected box")
            vector(proxy.get("center"),eid+".collider.center")
            vector(proxy.get("half_size"),eid+".collider.half_size",.001,1024)
            require(abs(t["rotation"][0])<.0001 and abs(t["rotation"][2])<.0001,
                    f"{eid}.collider: box collision supports upright yaw; use separate upright proxies for tilted models")
            require(kind in ("static","door"),f"{eid}: interactive markers and actors must not have opaque static colliders")
        if "floor" in e:
            require(kind == 'static', f"{eid}: floor triangles belong to static objects")
            require('collider' not in e, f"{eid}: use separate entities for floor triangles and opaque boxes")
            floor_triangle(e)
        if kind=="door": require("collider" in e,f"{eid}: door requires collision proxy")
        if kind=="light":
            number(e.get("radius"),eid+".radius",.1,128)
            number(e.get("intensity"),eid+".intensity",0,16)
            vector(e.get("color", [1,.75,.4]), eid+".color", 0, 1)
        if kind=="guard":
            enemy_type = e.get("enemy_type", "watchman")
            require(isinstance(enemy_type, str) and enemy_type in enemy_type_map,
                    f"{eid}.enemy_type: unknown enemy type {enemy_type!r}; choose "+", ".join(enemy_type_map))
            behavior = e.get("behavior", "patrol")
            require(isinstance(behavior, str) and behavior in ("patrol", "sentry"),
                    f"{eid}.behavior: expected patrol or sentry")
            defaults = enemy_type_map[enemy_type]
            number(e.get("speed", defaults["speed"]),eid+".speed",.05,4)
            number(e.get("sight_range", defaults["sight_range"]),eid+".sight_range",.1,128)
            number(e.get("hearing_range", defaults["hearing_range"]),eid+".hearing_range",.1,128)
        by_id[eid]=e; kinds[kind].append(e)
    for kind in ("spawn",):
        require(len(kinds[kind])==1,f"entities: exactly one {kind} required")
    require(len(kinds["guard"]) <= limits['enemies'], f"entities: maximum {limits['enemies']} enemies (guard objects); reduce enemy placements")
    require(1<=len(kinds["light"])<=limits['lights'], f"entities: expected 1-{limits['lights']} lights")
    objects = [e for e in entities if e["kind"] in ("door","control","loot","objective")]
    require(len(objects)<=limits['interactive_objects'], f"interactive objects: maximum {limits['interactive_objects']}")
    object_indices={e["id"]:i for i,e in enumerate(objects)}
    object_rows=[]
    for e in objects:
        ident=e["id"];kind=e["kind"]
        refs=e.get("targets",[e["target"]] if "target" in e else []) if kind=="control" else []
        require(isinstance(refs,list) and len(refs)<=64,f"{ident}.targets: expected up to 64 door IDs")
        mask=0
        for ref in refs:
            require(isinstance(ref,str) and ref in by_id and by_id[ref]["kind"]=="door",f"{ident}.target: invalid door reference")
            mask|=1<<object_indices[ref]
        require(kind!="control" or mask,f"{ident}: control needs at least one door target")
        value=e.get("value",1 if kind=="loot" else 0);required=e.get("required_loot",0)
        require(type(value) is int and 0<=value<=1000000,f"{ident}.value: expected 0..1000000")
        require(type(required) is int and 0<=required<=64000000,f"{ident}.required_loot: expected 0..64000000")
        radius=e.get("interaction_radius",1.5);number(radius,f"{ident}.interaction_radius",.05,128)
        zone=e.get("zone",False);require(type(zone) is bool and (not zone or kind=="objective"),f"{ident}.zone: only objectives may be zones")
        object_rows.append(dict(id=ident,kind=kind,position=e["transform"]["position"],targets=mask,value=value,required_loot=required,radius=radius,zone=zone))
    enemies = []
    for guard in kinds["guard"]:
        behavior = guard.get("behavior", "patrol")
        patrol = guard.get("patrol", [])
        minimum = 0 if behavior == "sentry" else 2
        require(isinstance(patrol,list) and minimum <= len(patrol) <= 32,
                f"{guard['id']}.patrol: expected {minimum}-32 waypoint references for {behavior} behavior")
        for ref in patrol:
            require(isinstance(ref,str) and ref in by_id and by_id[ref]["kind"]=="waypoint",f"{guard['id']}.patrol: invalid waypoint reference {ref!r}")
        defaults = enemy_type_map[guard.get("enemy_type", "watchman")]
        enemies.append({"id":guard["id"], "enemy_type":defaults["id"], "symbol":defaults["symbol"], "behavior":behavior,
                        "patrol_ids":list(patrol), "enemy_index":len(enemies),
                        **{key:float(guard.get(key, defaults[key])) for key in ("speed", "sight_range", "hearing_range")}})
    contacts=[]
    for enemy in enemies:
        character=characters.get(by_id[enemy["id"]]["model"])
        walk=next((clip for clip in character["clips"] if clip["id"]=="walk"),None) if character else None
        phases=[event["phase"] for event in walk["events"]] if walk else []
        require(len(phases)<=8,enemy["id"]+": maximum 8 walk contact markers")
        contacts.append({"stride":walk["stride_length"] if walk else 0,"phases":phases})
    models=[e for e in entities if "model" in e]
    for enemy in enemies:
        enemy["model_index"] = next(i for i, e in enumerate(models) if e["id"] == enemy["id"])
    for model in {e["model"] for e in models if "texture" in material_map[e["material"]]}:
        if model not in characters and model in mesh_paths:
            meshes[model] = read_obj(mesh_paths[model], textured=True)
    boxes=[collider(e) for e in entities if "collider" in e]
    floors=[floor_triangle(e) for e in entities if "floor" in e]
    minimum_boxes = 0 if study or floors else 1
    require(minimum_boxes<=len(boxes)<=limits['colliders'],
            f"colliders: expected {minimum_boxes}-{limits['colliders']} boxes")
    require(len(floors)<=limits['floors'], f"floors: maximum {limits['floors']} triangular surfaces")
    if not (study or is_streamed(data)):
        require(len(boxes)+len(floors)<=256, 'collision: maximum 256 combined boxes and floor triangles')
    require(len(models)<=limits["models"],f"models: maximum {limits['models']} instances")
    require(sum(len(meshes[e["model"]]["vertices"]) for e in models)<=limits["scene_vertices"],
            f"models: maximum {limits['scene_vertices']} instanced vertices")
    require(sum(len(meshes[e["model"]]["indices"])//3 for e in models)<=limits["scene_triangles"],
            f"models: maximum {limits['scene_triangles']} instanced triangles")
    if not study:
        for e in kinds["spawn"]+kinds["guard"]+kinds["waypoint"]:
            validate_actor_placement(e["transform"]["position"], boxes, e["id"], radius=.18 if e["kind"]=="spawn" else .17, floors=floors)
    test_starts = validate_test_starts(data, boxes, validate_placement=not study, floors=floors)
    # Prepare all pixels before publishing any generated file, so invalid image
    # input preserves the previous complete content build.
    for material in materials:
        if "texture" not in material: continue
        texture, png = prepare_texture(material["texture"], source_dir)
        existing = next((i for i,t in enumerate(textures) if t["id"] == texture["id"]), None)
        if existing is None:
            existing = len(textures)
            textures.append(texture)
            texture_artifacts[texture["png_path"]] = png
        texture_indices[material["id"]] = existing
    dependencies.append(("code:src/enemy_types.def", ENEMY_TYPES_PATH))
    dependencies.append(("code:src/content_limits.h", CONTENT_LIMITS_PATH))
    return {"by_id":by_id,"kinds":kinds,"meshes":meshes,"materials":material_map,"models":models,"colliders":boxes,"floors":floors,"dependencies":dependencies,
            "textures":textures,"texture_artifacts":texture_artifacts,"texture_indices":texture_indices,
            "projectors":projectors, "projector_masks":masks,
            "enemy_types":enemy_types,"enemies":enemies,"test_starts":test_starts,"characters":characters,
            "resolved_document":data,"resolved_catalog":resolved_catalog,"objects":object_rows,"object_indices":object_indices,"foot_contacts":contacts,
            "limits":limits, "authoring_only":study, "streamed_source":is_streamed(data)}


def atomic_write(path, data):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    payload=data if isinstance(data,bytes) else data.encode("utf-8")
    if path.exists() and path.read_bytes()==payload: return False
    temporary=path.with_name(path.name+f".{os.getpid()}.tmp")
    temporary.write_bytes(payload); os.replace(temporary,path)
    return True


def f(value):
    result=format(float(value),".9g")
    return result+("" if "." in result or "e" in result.lower() else ".0")+"f"


def vec(values): return "{"+", ".join(f(v) for v in values)+"}"


def projector_header(state, lines):
    masks, rows = {}, []
    for light, tile in zip(state.get("projectors", []), state.get("projector_masks", [])):
        name = "NULL"
        if tile:
            key = tuple(tile)
            if key not in masks:
                name = masks[key] = f"dl_demo_pane_{len(masks)}"
                values = [", ".join(f"0x{word:04x}" for word in tile[i:i+16]) for i in range(0, 1024, 16)]
                lines.append(f"static const uint16_t {name}[1024] __attribute__((aligned(16))) = {{\n    "+
                             ",\n    ".join(values)+"\n};")
            name = masks[key]
        fields = ["."+k+"="+vec(light[k]) for k in ("position", "target", "color")]
        fields += ["."+k+"="+f(light[k]) for k in ("width","height","intensity","shaft","dust","shadow","softness")]
        fields += [".open_intensity="+f(light.get("open_intensity", light["intensity"])), ".transmission="+name]
        rows.append("    {"+", ".join(fields)+"}")
    if not rows:
        return ""
    lines.append("static const DlProjector dl_demo_projectors[] = {\n"+",\n".join(rows)+"\n};")
    return f"    .projectors=dl_demo_projectors, .projector_count={len(rows)},\n"


def header(data, state):
    require(not state.get('authoring_only'), STUDY_PLAY_REASON)
    require(not state.get('streamed_source'), STREAM_PLAY_REASON)
    lines=['/* Generated 3D content. Edit canonical sources, not this file. */','#ifndef DL_DEMO_LEVEL_GENERATED_H','#define DL_DEMO_LEVEL_GENERATED_H','#include <stddef.h>','#include "game.h"']
    mesh_ids=list(state["meshes"])
    if state["characters"]:
        lines.append('#include "animation.h"')
        emitted = set()
        for character in state["characters"].values():
            if character["symbol"] not in emitted:
                lines.append(character_c(character, declarations=state.get("shared_characters", False)))
                emitted.add(character["symbol"])
    enemy_indices = {e["id"]:e["enemy_index"] for e in state["enemies"]}
    for i,mesh in enumerate(state["meshes"].values()):
        if mesh_ids[i] in state["characters"]:
            continue
        lines.append(f"static const DlVec3 dl_vertices_{i}[] = {{\n"+",\n".join("    "+vec(v) for v in mesh["vertices"])+"\n};")
        lines.append(f"static const uint16_t dl_indices_{i}[] = {{"+",".join(map(str,mesh["indices"]))+"};")
        if "uvs" in mesh:
            lines.append(f"static const DlVec2 dl_uvs_{i}[] = {{"+", ".join(vec(v) for v in mesh["uvs"])+"};")
        if "normals" in mesh:
            lines.append(f"static const DlNormal dl_normals_{i}[] = {{"+", ".join(
                "{"+", ".join(map(str,quantize_normal(normal)))+"}" for normal in mesh["normals"])+"};")
    mesh_rows = []
    for i, (ident, mesh) in enumerate(state["meshes"].items()):
        character = state["characters"].get(ident)
        if character:
            s = character["symbol"]
            mesh_rows.append(f"    {{{s}_vertices, {len(mesh['vertices'])}, {s}_indices, {len(mesh['indices'])}, {s}_uvs, {s}_normals, &{s}, 0}}")
        else:
            mesh_rows.append(f"    {{dl_vertices_{i}, {len(mesh['vertices'])}, dl_indices_{i}, {len(mesh['indices'])}, "+
                             (f"dl_uvs_{i}" if "uvs" in mesh else "NULL")+", "+
                             (f"dl_normals_{i}" if "normals" in mesh else "NULL")+", NULL, 0}")
    lines.append("static const DlMesh dl_demo_meshes[] = {\n"+",\n".join(mesh_rows)+"\n};")
    surfaces = [state["materials"][e["material"]] for e in state["models"]]
    has_surfaces = any(m.get("finish", "matte") != "matte" or m.get("detail") for m in surfaces)
    if has_surfaces:
        lines.append("static const DlSurface dl_demo_surfaces[] = {\n"+",\n".join(
            "    {DL_FINISH_%s, %d, %d}" % (m.get("finish", "matte").upper(),
                                           round(m.get("polish", .8)*255), m.get("detail", False))
            for m in surfaces)+"\n};")
    if state["textures"]:
        lines.append("static const DlTexture dl_demo_textures[] = {\n"+",\n".join(
            "    {"+json.dumps("rom:/textures/"+t["id"]+".sprite")+f", {t['width']}, {t['height']}"+"}"
            for t in state["textures"])+"\n};")
    lines.append("static const DlModelInstance dl_demo_models[] = {")
    for e in state["models"]:
        t=e["transform"]; material=state["materials"][e["material"]]; color=material["color"]
        emissive="{"+",".join(str(round(v*255)) for v in material.get("emissive", [0,0,0]))+"}"
        sides="true" if material.get("double_sided",True) else "false"
        highlight = str(e.get("loot_highlight", False)).lower()
        lines.append("    {"+f"{json.dumps(e['id'])}, {mesh_ids.index(e['model'])}, {vec(t['position'])}, {vec([math.radians(v) for v in t['rotation']])}, {vec(t['scale'])}, "+"{"+",".join(str(round(v*255)) for v in color)+"}, "+ROLES.get(e["kind"],"DL_MODEL_STATIC")+f", {state['texture_indices'].get(e['material'], -1)}, {emissive}, {sides}, {enemy_indices.get(e['id'], -1)}, {highlight}"+", {NULL,NULL}},")
    lines.append("};\nstatic const DlCollider dl_demo_colliders[] = {")
    for box in state["colliders"]:
        lines.append("    {"+f"{vec(box['center'])}, {vec(box['half_size'])}, {f(box['yaw'])}, "+("true" if box["door"] else "false")+"},")
    lines.append("};")
    if state.get('floors'):
        lines.append('static const DlFloorTriangle dl_demo_floors[] = {' + ','.join(
            '{.vertices={' + ','.join(vec(point) for point in floor['vertices']) + '}}' for floor in state['floors']) + '};')
    kinds,by_id=state["kinds"],state["by_id"]
    spawn=kinds["spawn"][0]
    for enemy in state["enemies"]:
        if enemy["patrol_ids"]:
            lines.append(f"static const DlVec3 dl_enemy_patrol_{enemy['enemy_index']}[] = {{"+",".join(vec(by_id[ref]["transform"]["position"]) for ref in enemy["patrol_ids"])+"};")
    if state["enemies"]:
        lines.append("static const DlEnemyDef dl_demo_enemies[] = {")
        for enemy in state["enemies"]:
            t = by_id[enemy["id"]]["transform"]
            route = f"dl_enemy_patrol_{enemy['enemy_index']}" if enemy["patrol_ids"] else "NULL"
            lines.append("    {"+f".id={json.dumps(enemy['id'])}, .type=DL_ENEMY_{enemy['symbol']}, .behavior=DL_BEHAVIOR_{enemy['behavior'].upper()}, "+
                         f".spawn={vec(t['position'])}, .yaw={f(math.radians(t['rotation'][1]))}, .patrol={route}, .patrol_count={len(enemy['patrol_ids'])}, "+
                         f".speed={f(enemy['speed'])}, .sight_range={f(enemy['sight_range'])}, .hearing_range={f(enemy['hearing_range'])}"+"},")
        lines.append("};")
    lines.append("static const DlLight dl_demo_lights[] = {"+",".join("{"+vec(e["transform"]["position"])+", "+f(e["radius"])+", "+f(e["intensity"])+", "+vec(e.get("color",[1,.75,.4]))+"}" for e in kinds["light"])+"};")
    if state["test_starts"]:
        lines.append("static const DlStartPreset dl_demo_test_starts[] = {")
        for start in state["test_starts"]:
            lines.append("    {"+f".id={json.dumps(start['id'])}, .label={json.dumps(start['label'])}, "+
                         f".position={vec(start['position'])}, .yaw={f(math.radians(start['yaw']))}, .pitch={f(math.radians(start['pitch']))}, "+
                         f".door_open={str(start['door_open']).lower()}, .crouched={str(start['crouched']).lower()}"+"},")
        lines.append("};")
    lines.append("static const int16_t dl_collider_objects[] = {"+",".join(str(state["object_indices"].get(box["id"],-1)) for box in state["colliders"])+"};")
    if state["objects"]:
        lines.append("static const DlObjectDef dl_objects[] = {")
        for row in state["objects"]:
            lines.append("    {"+json.dumps(row["id"])+", DL_OBJECT_"+row["kind"].upper()+", "+vec(row["position"])+", UINT64_C("+str(row["targets"])+"), "+str(row["value"])+", "+str(row["required_loot"])+", "+f(row["radius"])+", "+str(row["zone"]).lower()+"},")
        lines.append("};")
    if not state["objects"]: lines.append("static const DlObjectDef dl_objects[1] = {{0}};")
    if state["foot_contacts"]:
        lines.append("static const DlFootContacts dl_contacts[] = {"+",".join("{"+f(row["stride"])+",{"+(",".join(map(str,row["phases"])) or "0")+"},"+str(len(row["phases"]))+"}" for row in state["foot_contacts"])+"};")
    projector_fields=projector_header(state, lines)
    env=data.get("environment")
    environment="{.enabled=false}"
    if env is not None:
        direction=env["moon_direction"]; length=math.sqrt(sum(v*v for v in direction))
        env=dict(env,moon_direction=[v/length for v in direction])
        environment="{.enabled=true, "+", ".join("."+key+"="+(vec(value) if isinstance(value,list) else f(value)) for key,value in env.items() if key in ("ambient","moon_direction","moon_color","moon_intensity","fog_color","fog_near","fog_far","sky_top","sky_bottom","exposure"))+"}"
    lines.append("static const DlLevel dl_demo_level = {\n"+projector_fields+f"    .version=2, .title={json.dumps(data['title'])}, .colliders=dl_demo_colliders, .collider_count={len(state['colliders'])},\n    .meshes=dl_demo_meshes, .mesh_count={len(mesh_ids)}, .models=dl_demo_models, .model_count={len(state['models'])},\n    .spawn={vec(spawn['transform']['position'])}, .spawn_yaw={f(math.radians(spawn['transform']['rotation'][1]))},\n    .enemies="+("dl_demo_enemies" if state["enemies"] else "NULL")+f", .enemy_count={len(state['enemies'])}, .control={vec(kinds['control'][0]['transform']['position'] if kinds['control'] else [0,0,0])}, .objective={vec(kinds['objective'][0]['transform']['position'] if kinds['objective'] else [0,0,0])},\n    .lights=dl_demo_lights, .light_count={len(kinds['light'])},\n    .environment={environment}, .textures="+("dl_demo_textures" if state["textures"] else "NULL")+f", .texture_count={len(state['textures'])},\n    .test_starts="+("dl_demo_test_starts" if state["test_starts"] else "NULL")+f", .test_start_count={len(state['test_starts'])}, .floors="+('dl_demo_floors' if state.get('floors') else 'NULL')+f", .floor_count={len(state.get('floors',[]))}\n"+"};\n#endif\n")
    lines[-1]=lines[-1].replace("\n};\n#endif", ", .objects="+"dl_objects"+", .object_count="+str(len(state["objects"]))+", .collider_objects=dl_collider_objects, .foot_contacts="+("dl_contacts" if state["foot_contacts"] else "NULL")+"\n};\n#endif")
    if state.get("baked_lighting"):
        lines[-1] = lines[-1].replace("\n};\n#endif", ", .baked_lighting=" + json.dumps(state["baked_lighting"]) + "\n};\n#endif")
    if has_surfaces:
        lines[-1] = lines[-1].replace("\n};\n#endif", ", .surfaces=dl_demo_surfaces\n};\n#endif")
    lines[-1] = lines[-1].replace("\n};\n#endif", ", .renderer_source_sha256=" + json.dumps(
        state.get("renderer_source_sha256", diagnostics.source_identity(data))) + "\n};\n#endif")
    return "\n".join(lines)


def play_package(data, state):
    """Pointer-free desktop simulation view of the same validated ROM inputs."""
    require(not state.get('authoring_only'), STUDY_PLAY_REASON)
    require(not state.get('streamed_source'), STREAM_PLAY_REASON)
    data = state["resolved_document"]
    kinds, by_id = state["kinds"], state["by_id"]
    environment = dict(data.get("environment", {}))
    if environment:
        direction = environment["moon_direction"]
        length = math.sqrt(sum(v*v for v in direction))
        environment["moon_direction"] = [v/length for v in direction]
    enemies = []
    for enemy in state["enemies"]:
        transform = by_id[enemy["id"]]["transform"]
        enemies.append(dict(enemy, spawn=transform["position"], yaw=math.radians(transform["rotation"][1]),
                            patrol=[by_id[ref]["transform"]["position"] for ref in enemy["patrol_ids"]]))
    starts = [dict(start, yaw=math.radians(start["yaw"]), pitch=math.radians(start["pitch"]))
              for start in state["test_starts"]]
    hinges = {}
    for door in kinds["door"]:
        vertices = state["meshes"][door["model"]]["vertices"]
        scale = door["transform"]["scale"]
        hinges[door["id"]] = [min(v[0] for v in vertices)*scale[0],
                              (min(v[2] for v in vertices)+max(v[2] for v in vertices))*.5*scale[2]]
    result = {"format": "darklantern-play", "version": 1, "title": data["title"],
              "colliders": state["colliders"], "floors": state.get('floors',[]), "enemies": enemies,
              "spawn": kinds["spawn"][0]["transform"]["position"],
              "spawn_yaw": math.radians(kinds["spawn"][0]["transform"]["rotation"][1]),
              "control": kinds["control"][0]["transform"]["position"] if kinds["control"] else [0,0,0],
              "objective": kinds["objective"][0]["transform"]["position"] if kinds["objective"] else [0,0,0],
              "lights": [dict(position=e["transform"]["position"], radius=e["radius"], intensity=e["intensity"],
                              color=e.get("color", [1,.75,.4])) for e in kinds["light"]],
              "environment": environment, "test_starts": starts, "door_hinges": hinges,
              "entities": data["entities"], "objects": state["objects"], "foot_contacts": state["foot_contacts"], "collider_objects": [state["object_indices"].get(box["id"],-1) for box in state["colliders"]]}
    if state.get("projectors"):
        result["projectors"] = state["projectors"]
    digest = hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":")).encode())
    for uri, path in sorted(state["dependencies"]):
        digest.update(uri.encode()); digest.update(b"\0"); digest.update(path.read_bytes())
    result["fingerprint"] = digest.hexdigest()
    return result


def mesh_gltf(mesh):
    # Expand triangle corners for the preview while retaining authored smooth
    # normals/hard seams. Legacy meshes still derive geometric flat normals.
    vertices,normals,uvs=[],[],[]
    for i in range(0,len(mesh["indices"]),3):
        points=[mesh["vertices"][j] for j in mesh["indices"][i:i+3]]
        if "normals" in mesh:
            normals.extend(mesh["normals"][j] for j in mesh["indices"][i:i+3])
        else:
            a,b=[[points[k][j]-points[0][j] for j in range(3)] for k in (1,2)]
            n=[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
            length=math.sqrt(sum(v*v for v in n)); n=[v/length for v in n]
            normals.extend([n,n,n])
        vertices.extend(points)
        if "uvs" in mesh: uvs.extend(mesh["uvs"][j] for j in mesh["indices"][i:i+3])
    pb=struct.pack("<"+"f"*len(vertices)*3,*(v for p in vertices for v in p))
    nb=struct.pack("<"+"f"*len(normals)*3,*(v for p in normals for v in p))
    ub=struct.pack("<"+"f"*len(uvs)*2,*(v for p in uvs for v in p)) if uvs else b""
    result={"asset":{"version":"2.0","generator":"DarkLantern64 OBJ compiler"},"buffers":[{"byteLength":len(pb+nb+ub),"uri":"data:application/octet-stream;base64,"+base64.b64encode(pb+nb+ub).decode()}],"bufferViews":[{"buffer":0,"byteOffset":0,"byteLength":len(pb)},{"buffer":0,"byteOffset":len(pb),"byteLength":len(nb)}],"accessors":[{"bufferView":0,"componentType":5126,"count":len(vertices),"type":"VEC3","min":[min(p[j] for p in vertices) for j in range(3)],"max":[max(p[j] for p in vertices) for j in range(3)]},{"bufferView":1,"componentType":5126,"count":len(vertices),"type":"VEC3"}],"meshes":[{"primitives":[{"attributes":{"POSITION":0,"NORMAL":1}}]}],"nodes":[{"mesh":0}],"scenes":[{"nodes":[0]}],"scene":0}
    if uvs:
        result["bufferViews"].append({"buffer":0,"byteOffset":len(pb+nb),"byteLength":len(ub)})
        result["accessors"].append({"bufferView":2,"componentType":5126,"count":len(uvs),"type":"VEC2"})
        result["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]=2
    return result


def projector_preview(light, mask):
    """Two editable scene handles. The desktop spotlight approximates the parallel ROM projection."""
    dx,dy,dz = (b-a for a,b in zip(light["position"], light["target"]))
    distance = math.hypot(dx,dy,dz)
    size = max(light["width"], light["height"])
    angle = min(80, math.degrees(math.atan2(size*.5, distance)))
    rotation = [math.degrees(math.atan2(dy,math.hypot(dx,dz))), math.degrees(math.atan2(-dx,-dz)), 0]
    spot = dict(type="spot", color=light["color"]+[light["intensity"]*(distance**2)*1.6],
                radius=.15, range=distance+size, outerConeAngle=angle, innerConeAngle=angle*.72,
                castShadows=light["shadow"]>0)
    if mask:
        spot["gelTextureUri"] = "file://textures/pane-"+light["id"]+".png"
    return [dict(name="Projector "+light["id"], light=spot,
                 transform=dict(position=light["position"], rotation=quaternion(rotation), scale=[1,1,1])),
            dict(name="Receiver "+light["id"],
                 transform=dict(position=light["target"], rotation=quaternion([0,0,0]), scale=[1,1,1]))]


def projector_png(mask):
    from io import BytesIO
    from PIL import Image
    # Use the same quantized transmission map as the N64 texture.
    rgb = bytes(((word >> shift)&31)*255//31 for word in mask for shift in (11,6,1))
    with BytesIO() as encoded:
        Image.frombytes("RGB",(32,32),rgb).save(encoded,format="PNG")
        return encoded.getvalue()


def preview_scene(data,state):
    data=state["resolved_document"]
    mats=list(state["materials"])
    materials=[{"id":i+1,"name":m["id"],"shadingModel":"PBR","baseColor":m["color"],"roughness":.85,"metallic":0,"ambient":.3,"displacementIntensity":0} for i,m in enumerate(data["materials"])]
    environment=data.get("environment")
    for material,source in zip(materials,data["materials"]):
        finish = source.get("finish", "matte")
        if finish != "matte":
            # Desktop PBR approximates the ROM's view-dependent reflection bands.
            tint = (1, .73, .32) if finish == "brass" else (.81, .9, 1)
            color = source["color"]
            material.update(metallic=.9, roughness=.58-.48*source.get("polish", .8),
                            baseColor=[color[i]*tint[i] for i in range(3)] + [color[3]])
        material["emissive"]=source.get("emissive",[0,0,0])+[1]
        # Preserve material intent in preview metadata. The current desktop
        # renderer remains two-sided; N64 rendering applies this culling flag.
        material["doubleSided"]=source.get("double_sided",True)
        if environment: material["ambient"]=sum(environment["ambient"])/3
        if source["id"] in state["texture_indices"]:
            texture=state["textures"][state["texture_indices"][source["id"]]]
            material["textures"]={"albedo":"file://textures/"+texture["id"]+".png"}
            # The ROM modulates the texel by the emissive term. An untextured
            # emissive factor would turn patterned glass into a solid white disc.
            if any(light.get("texture") == source["id"] for light in state.get("projectors", [])):
                material["textures"]["emissive"] = material["textures"]["albedo"]
                material["emissive"][3] = max(material["emissive"][:3])
    entities=[]
    for e in data["entities"]:
        t=e["transform"]
        out={"name":e["id"],"transform":{"position":t["position"],"rotation":quaternion(t["rotation"]),"scale":t["scale"]}}
        if "model" in e:
            out.update(mesh="file://meshes/"+e["model"]+".gltf",material="gen://basic",materialId=mats.index(e["material"])+1)
        if e["kind"]=="light":
            out["light"]={"type":"point","color":e.get("color",[1,.75,.4])+[e["intensity"]*12],"radius":.15,"range":e["radius"]*2}
        entities.append(out)
    eye, angles, orbit = [0,19,22], [-42,0,0], 29
    if state.get("projectors"):
        # An overhead camera usually lands outside a closed room.
        start = state["kinds"]["spawn"][0]["transform"]
        x,y,z = start["position"]
        eye, angles, orbit = [x,y+1.5,z], [0,start["rotation"][1]+180,0], 5
    entities.append({"name":"Editor camera","transform":{"position":eye,"rotation":quaternion(angles),"scale":[1,1,1]},"camera":{"active":True,"fov":55,"nearPlane":.1,"farPlane":200,"exposure":environment["exposure"] if environment else 1,"orbitDistance":orbit}})
    for light, mask in zip(state.get("projectors", []), state.get("projector_masks", [])):
        entities.extend(projector_preview(light, mask))
    moon_rotation=[-25,0,0]; moon_color=[.75,.85,1,1.5]
    if environment:
        direction=environment["moon_direction"]; length=math.sqrt(sum(v*v for v in direction))
        moon_rotation=[-math.degrees(math.asin(direction[1]/length)),math.degrees(math.atan2(direction[0],direction[2])),0]
        moon_color=environment["moon_color"]+[environment["moon_intensity"]]
    entities.append({"name":"Editor moon" if environment else "Editor fill","transform":{"position":[0,0,0],"rotation":quaternion(moon_rotation),"scale":[1,1,1]},"light":{"type":"directional","color":moon_color,"castShadows":bool(environment),"cascadeCount":1,"shadowDistance":30,"shadowDepth":50}})
    return {"entities":entities,"materials":materials,"effects":[],
            "metadata":{"darklantern":{"asset_packs":data.get("asset_packs",[]),"resolved_catalog":state["resolved_catalog"],
                "authoring_profile":data.get('authoring_profile'), "playable":not (state.get('authoring_only', False) or state.get('streamed_source', False))}}}


class _LevelPreflight:
    """One validated resident level, retained only until its bundle publishes it."""
    def __init__(self, source):
        self.source = Path(source).resolve()
        self.raw = self.source.read_bytes()
        self.state = validate(json.loads(self.raw), self.source.parent)
        self.hashes = {path: hashlib.sha256(path.read_bytes()).digest()
                       for _, path in self.state["dependencies"]}


def compile_level(source=ROOT/"content/first_room.json",output=ROOT/"build",asset_root=None, *,
                  shared_characters=None, authoring=False, _prepared=None):
    started=time.perf_counter(); source,output=Path(source),Path(output)
    raw=source.read_bytes(); data=json.loads(raw)
    if _prepared is None:
        state=validate(data,asset_root or source.parent, authoring=authoring)
    else:
        require(isinstance(_prepared, _LevelPreflight) and not authoring and asset_root is None and
                source == _prepared.source and raw == _prepared.raw,
                "Level source changed after bundle validation: " + str(source))
        state = _prepared.state
    state["renderer_source_sha256"] = diagnostics.source_identity(data)
    data=state["resolved_document"]
    state["shared_characters"] = shared_characters is not None
    detail_advice = {}
    if authoring and any(m.get("detail") for m in data["materials"]):
        try:
            from detail_pages import preview_choices
        except ModuleNotFoundError:
            from tools.detail_pages import preview_choices
        detail_advice = preview_choices(state, asset_root or source.parent)
    if shared_characters is not None:
        for character in state["characters"].values():
            shared_characters[character["symbol"]] = character
    digest=hashlib.sha256(raw)
    for uri,path in state["dependencies"]:
        payload = path.read_bytes()
        if _prepared is not None:
            require((uri.startswith("code:") or (source.parent / uri).resolve() == path) and
                    hashlib.sha256(payload).digest() == _prepared.hashes[path],
                    "Level asset changed after bundle validation: " + str(path))
        digest.update(uri.encode()); digest.update(b"\0"); digest.update(payload)
    lighting, lighting_payload = None, None
    if not (state['authoring_only'] or state['streamed_source']) and data.get("environment") is not None and len(state["kinds"]["door"])<=1 and any(
            e["kind"] not in ("guard", "objective") and e["model"] not in state["characters"]
            for e in state["models"]):
        # The worker needs complete character definitions even when the ROM
        # bundle shares those arrays in a separate translation unit. Bake the
        # unlinked, unbaked header so no path/signature feeds back into its key.
        standalone = dict(state, shared_characters=False)
        lighting, lighting_payload = prepare_lighting(header(data, standalone))
        state["baked_lighting"] = "rom:/" + lighting["path"][len("romfs/"):]
    artifacts={output/"editor-assets/levels/first_room.json":json.dumps(preview_scene(data,state),indent=2)+"\n"}
    if state['authoring_only']:
        artifacts[output/'generated/play.json'] = json.dumps(dict(format='darklantern-authoring-study', version=1,
            playable=False, authoring_profile=data['authoring_profile'], reason=STUDY_PLAY_REASON), indent=2)+'\n'
    elif state['streamed_source']:
        artifacts[output/'generated/play.json'] = json.dumps(dict(format='darklantern-stream-source', version=1,
            playable=False, authoring_profile=data['authoring_profile'], reason=STREAM_PLAY_REASON), indent=2)+'\n'
    else:
        artifacts[output/'generated/demo_level.h'] = header(data,state)
        artifacts[output/'generated/play.json'] = json.dumps(play_package(data,state),indent=2)+'\n'
    if lighting is not None:
        artifacts[output/lighting["path"]] = lighting_payload
    artifacts[output/"generated/lighting_report.json"] = json.dumps(lighting, indent=2)+"\n"
    artifacts.update((output/path,png) for path,png in state["texture_artifacts"].items())
    for light, mask in zip(state["projectors"], state["projector_masks"]):
        if mask:
            artifacts[output / "editor-assets/textures" / ("pane-"+light["id"]+".png")] = projector_png(mask)
    for ident,mesh in state["meshes"].items(): artifacts[output/f"editor-assets/meshes/{ident}.gltf"]=json.dumps(mesh_gltf(mesh),separators=(",",":"))+"\n"
    for ident, character in state["characters"].items():
        preview = {k: character[k] for k in ("id", "head_bone", "bounds_center", "bounds_radius", "encoded_bytes")}
        bind_mesh = {key: character["mesh"][key] for key in ("vertices", "uvs", "indices")}
        # Dynamic editor skinning consumes the target normal directions, not
        # the higher-precision Blender normals discarded by the N64 format.
        bind_mesh["normals"] = []
        for normal in character["mesh"]["normals"]:
            target = quantize_normal(normal)
            length = math.sqrt(sum(v*v for v in target))
            bind_mesh["normals"].append([v/length for v in target])
        preview.update(schema_version=1, source_sha256=character["source_sha256"], vertex_bones=character["mesh"]["joints"],
                       bind_mesh=bind_mesh,
                       bones=[{"name": b["id"], "parent": b["parent"],
                               "rest": {k: b[k] for k in ("translation", "rotation")}, "inverse_bind": b["inverse_bind"]}
                              for b in character["bones"]], sockets=character["sockets"], clips=[], joint_meshes=[],
                       cross_joint_triangles=character["report"]["cross_joint_triangles"])
        # Animation, skin weights and bind attributes can change in-place in a
        # fixed-topology preview. Only the vertex count and index sequence need
        # a different GPU allocation; a full source hash would leak one mesh
        # per character instance on every artist animation re-export.
        preview["topology_sha256"] = hashlib.sha256(json.dumps(
            {"vertex_count": len(character["mesh"]["vertices"]), "indices": character["mesh"]["indices"]},
            separators=(",", ":")).encode("utf-8")).hexdigest()
        for clip in character["clips"]:
            cooked_clip = {k: clip[k] for k in ("id", "duration", "stride_length", "translation_scale", "sample_count", "loop")}
            cooked_clip["tracks"] = [{**t, "channel": "rotation" if t["channel"] == 0 else "translation"} for t in clip["tracks"]]
            cooked_clip["events"] = [{**e, "kind": "foot_left" if e["kind"] == 0 else "foot_right"} for e in clip["events"]]
            preview["clips"].append(cooked_clip)
        for joint, mesh in joint_meshes(character).items():
            uri = f"meshes/{ident}-joint-{joint}.gltf"
            artifacts[output/"editor-assets"/uri] = json.dumps(mesh_gltf(mesh), separators=(",", ":"))+"\n"
            preview["joint_meshes"].append({"joint": joint, "uri": uri})
        artifacts[output/f"editor-assets/characters/{ident}.json"] = json.dumps(preview, separators=(",", ":"))+"\n"
    changed=[str(path.relative_to(output)) for path,text in artifacts.items() if atomic_write(path,text)]
    if state['streamed_source']:
        stale_header = output / 'generated/demo_level.h'
        if stale_header.exists():
            stale_header.unlink()
            changed.append('generated/demo_level.h')
    vertices=sum(len(state["meshes"][e["model"]]["vertices"]) for e in state["models"])
    triangles=sum(len(state["meshes"][e["model"]]["indices"])//3 for e in state["models"])
    # Two local aliases of one character share the emitted source-hash arrays.
    # Static OBJ aliases retain their existing independently emitted arrays.
    compiled_meshes = [mesh for ident, mesh in state["meshes"].items() if ident not in state["characters"]]
    unique_characters = {c["source_sha256"]: c for c in state["characters"].values()}
    compiled_meshes.extend(c["mesh"] for c in unique_characters.values())
    normal_bytes=sum(len(m.get("normals",[]))*3 for m in compiled_meshes)
    arrays=sum(len(m["vertices"])*12+len(m["indices"])*2+len(m.get("uvs",[]))*8 for m in compiled_meshes)+normal_bytes
    model_indices = {model['id']: index for index, model in enumerate(state['models'])}
    report={
        "version":2, "source_sha256":digest.hexdigest(), "title":data["title"], "lighting":lighting,
        "resolved_catalog":state["resolved_catalog"], "limits":dict(state['limits']),
        # Per-mesh costs let the editor account for edits and new instances
        # immediately, even before a draft that exceeds a limit can cook.
        "mesh_budgets": {ident: dict(vertices=len(mesh["vertices"]), triangles=len(mesh["indices"])//3,
                                     minimum=[min(v[i] for v in mesh["vertices"]) for i in range(3)],
                                     maximum=[max(v[i] for v in mesh["vertices"]) for i in range(3)])
                         for ident, mesh in state["meshes"].items()} if not data.get("authoring_profile") else {},
        "authoring_only":state['authoring_only'], "authoring_profile":data.get('authoring_profile'),
        "playable":not (state['authoring_only'] or state['streamed_source']),
        "dependencies":[{"uri":uri,"sha256":hashlib.sha256(path.read_bytes()).hexdigest()} for uri,path in state["dependencies"]],
        "counts":{"entities":len(data["entities"]), "meshes":len(state["meshes"]), "models":len(state["models"]),
                  "colliders":len(state["colliders"]), "floors":len(state['floors']), "instanced_vertices":vertices, "instanced_triangles":triangles,
                  "lights":len(state["kinds"]["light"]), "enemies":len(state["enemies"]),
                  "test_starts":len(state["test_starts"]),
                  "patrol_points":sum(len(enemy["patrol_ids"]) for enemy in state["enemies"])},
        "compiled_geometry_bytes":0 if state['streamed_source'] else arrays,
        "authoring_geometry_bytes":arrays,
        "compiled_normal_bytes":normal_bytes,
        "characters": {ident: character["report"] for ident, character in state["characters"].items()},
        "memory_note":("Host source-study geometry estimate only; no ROM header or runnable simulation is emitted. "
                       "Preview capacity does not provide runtime streaming or an N64 memory budget."
                       if state['authoring_only'] else
                       "Stream source geometry estimate only; mission cooking validates bounded working sets. No resident header or runnable simulation is emitted."
                       if state['streamed_source'] else
                       "Geometry arrays only; runtime buffers, state and other data need separate RDRAM measurement. Baseline 8 MiB."),
        "ids":{e["id"]:{"kind":e["kind"],"source_index":i,"transform":e["transform"],
                         "loot_highlight":e.get("loot_highlight", False),
                         "model_index":model_indices.get(e['id'])}
               for i,e in enumerate(data["entities"])},
        "enemy_types":[{key:value for key,value in enemy_type.items() if key != "symbol"} for enemy_type in state["enemy_types"]],
        "enemy_instances":{enemy["id"]:{key:value for key,value in enemy.items() if key not in ("id", "symbol")}
                           for enemy in state["enemies"]},
        "test_starts":state["test_starts"],
        # Kept for older clients; new authoring tools use each enemy's patrol_ids.
        "patrol_ids":state["enemies"][0]["patrol_ids"] if state["enemies"] else [],
        "changed_artifacts":changed, "elapsed_ms":round((time.perf_counter()-started)*1000,2),
    }
    texture_report={"version":1,"textures":state["textures"], **texture_memory_summary(state["textures"])}
    report["textures"]=texture_report
    if authoring:
        report["material_uvs"] = {name: bool(mesh.get("uvs") or mesh.get("supports_uvs"))
                                  for name, mesh in state["meshes"].items()}
    if detail_advice:
        report["detail_advice"] = detail_advice
    report["render_settings"] = {
        "hardware_aa": data.get("render_settings", {}).get("hardware_aa", False),
        "projectors": len(data.get("projectors", [])),
        "detail": [m["id"] for m in data["materials"] if m.get("detail")],
        "metals": [m["id"] for m in data["materials"] if m.get("finish", "matte") != "matte"],
    }
    report["recipe_sources"] = recipe_sources(ROOT)
    report["renderer_diagnostics"] = diagnostics.resident_renderer(data, state,
        standalone_status="loaded" if lighting is not None else "unconfigured")
    report["renderer_diagnostics"]["identity"].update(source_sha256=report["source_sha256"],
        source_file_sha256=hashlib.sha256(raw).hexdigest())
    cache_bytes = triangles * 48 if data.get("environment") is not None else 0
    report["resource_diagnostics"] = dict(schema_version=1, basis="cooked_estimate",
        memory=dict(geometry_resident_bytes=report["compiled_geometry_bytes"],
            standalone_lighting_rom_bytes=lighting["bytes"] if lighting else 0,
            host_worker_cache_bytes=lighting["bytes"] if lighting else 0,
            renderer_night_cache_bytes=cache_bytes if report["playable"] else None,
            embedded_rgba_in_package_bytes=0, bootstrap_rgba_resident_bytes=0,
            known_target_resident_bytes=report["compiled_geometry_bytes"] + cache_bytes if report["playable"] else None,
            known_target_rom_bytes=report["compiled_geometry_bytes"] + (lighting["bytes"] if lighting else 0) if report["playable"] else None,
            total_target_resident_bytes=None, total_target_rom_bytes=None,
            unknown_target_costs=["ROM metadata, textures, code and audio", "model descriptors and gameplay state", "packed geometry and textures", "animation state", "audio", "code and display/depth buffers"],
            accounting_note="Standalone lighting is one ROM asset; its host cache is a copy, excluded from target totals. Geometry arrays and renderer two-state RGBA cache are distinct target allocations. Totals remain unknown until all costs are measured."))
    atomic_write(output/"generated/character_report.json", json.dumps({"version": 1, "characters": report["characters"]}, indent=2)+"\n")
    atomic_write(output/"generated/texture_report.json",json.dumps(texture_report,indent=2)+"\n")
    atomic_write(output/"generated/level_report.json",json.dumps(report,indent=2)+"\n")
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",nargs="?",type=Path,default=ROOT/"content/first_room.json")
    p.add_argument("--output",type=Path,default=ROOT/"build")
    p.add_argument("--asset-root",type=Path)
    p.add_argument("--validate-only",action="store_true")
    p.add_argument("--authoring-preview",action="store_true",help="Allow explicitly marked source studies for host preview only")
    a=p.parse_args()
    try:
        if a.validate_only: validate(json.loads(a.source.read_text()),a.asset_root or a.source.parent,authoring=a.authoring_preview); print('{"ok":true}')
        else: print(json.dumps(compile_level(a.source,a.output,a.asset_root,authoring=a.authoring_preview),indent=2))
    except (ContentError,ValueError,OSError,KeyError,TypeError) as error:
        print(f"Content error: {error}",file=sys.stderr); return 1
    return 0


if __name__=="__main__": raise SystemExit(main())
