"""Bake the same guard walk as I4 sprites and palette-animated CI8 shadows."""
import json
import math
from pathlib import Path
import tempfile
from zlib import crc32

if __package__:
    from . import cook_lighting, meridian_shadow_study as study
else:
    import cook_lighting
    import meridian_shadow_study as study


SECTORS = PHASES = 8
PIXELS = study.W*study.H
I4_BYTES = SECTORS*PHASES*PIXELS//2
CI8_BYTES = SECTORS*(PIXELS+256*PHASES)
DX,DZ = study.FEET[0]-study.MOON[0],study.FEET[2]-study.MOON[2]


def _rotate(p, cosine, sine):
    """Positive game yaw rotates +Z toward +X, about the actor's feet."""
    fx,_,fz = study.FEET
    x,y,z = p
    return (fx+cosine*(x-fx)+sine*(z-fz),y,fz-sine*(x-fx)+cosine*(z-fz))


def _i4(mask):
    """Both RDP I4 channels use the high nibble for the left texel."""
    return bytes(((a+8)//17<<4) | ((b+8)//17) for a,b in zip(mask[::2],mask[1::2],strict=True))


def _iou(a,b):
    return sum(map(min,a,b))/sum(map(max,a,b))


def _cook(work):
    poses,triangles,inputs = study._poses(work)
    i4,ci8 = bytearray(),bytearray()
    sprite_scores,palette_scores = [],[]
    for sector in range(SECTORS):
        theta = sector*math.tau/SECTORS
        c,s = math.cos(theta),math.sin(theta)
        masks = [study.raster([study.project(_rotate(p,c,s)) for p in pose],triangles)
                 for pose in poses]
        # Alternate poses are reserved as references. At a midpoint the
        # nearest-frame path rounds up, including the wrap back to phase 0.
        train = masks[::2]
        sprites = [_i4(mask) for mask in train]
        i4.extend(b"".join(sprites))
        ids,rows = study.fit(train)
        ci8.extend(ids)
        ci8.extend(rows)
        decoded = [bytes(rows[PHASES*i+n] for i in ids) for n in range(PHASES)]
        for n,reference in enumerate(masks[1::2]):
            other = (n+1)%PHASES
            raw = bytes(17*v for b in sprites[other] for v in (b>>4,b&15))
            sprite_scores.append(_iou(reference,raw))
            palette_scores.append(_iou(reference,study.midpoint(decoded[n],decoded[other])))
    if len(i4)!=I4_BYTES or len(ci8)!=CI8_BYTES:
        raise ValueError("Invalid walk shadow atlas layout")
    blob = bytes(i4+ci8)
    def scores(samples):
        return dict(mean_iou=sum(samples)/len(samples),worst_iou=min(samples))
    report = dict(bytes=len(blob),sha256=cook_lighting.digest(blob),crc32=crc32(blob),
                  sectors=SECTORS,phases=PHASES,i4_bytes=len(i4),ci8_bytes=len(ci8),
                  held_out_midpoints=len(sprite_scores),i4_nearest=scores(sprite_scores),
                  ci8_interpolation=scores(palette_scores),inputs=inputs)
    return blob,report


def _signature(level):
    # The cooked level points at an external guard symbol. Include the
    # source rig and asset pack as well as the compiler and pose worker.
    root = study.ROOT
    paths = [root/"src"/name for name in ("animation.c","animation.h","game.h","enemy_types.def",
                                          "render_transform.c","render_transform.h","render_camera.h")]
    paths += [root/"tools"/name for name in ("meridian_shadow_atlas.py","meridian_shadow_study.py",
                                             "lantern_palette.py","cook_lighting.py","compile_level.py",
                                             "character_assets.py","asset_pack.py")]
    paths += [root/"content"/name for name in ("meridian.json","assets/guard/pack.json",
                                               "assets/guard/guard.character.json")]
    _,_,compiler = cook_lighting.host_compiler()
    recipe = dict(compiler=compiler,level=cook_lighting.digest(level.read_bytes()),
                  sources=[cook_lighting.digest(p.read_bytes()) for p in paths])
    return cook_lighting.digest(json.dumps(recipe,sort_keys=True).encode())


def _atlas(level, cache):
    key = _signature(level) if level else None
    if key:
        binary,metadata = cache/(key+".bin"),cache/(key+".json")
        try:
            blob = binary.read_bytes()
            report = json.loads(metadata.read_bytes())
            if (len(blob)==I4_BYTES+CI8_BYTES and report["sha256"]==cook_lighting.digest(blob)
                    and report["crc32"]==crc32(blob) and report["bytes"]==len(blob)):
                return blob,report
        except (OSError,ValueError,KeyError,TypeError):
            pass
    cache.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as work:
        blob,report = _cook(Path(work))
    if key:
        if key!=_signature(level):
            raise ValueError("Shadow atlas inputs changed during the cook")
        cook_lighting.atomic(binary,blob)
        cook_lighting.atomic(metadata,json.dumps(report,sort_keys=True).encode())
    return blob,report


def write_atlas(header: Path, binary: Path, level: Path=None, *, cache_root=None) -> dict:
    """Store I4[sector][phase] followed by CI8[sector]{indices, alpha[256][8]}."""
    cache = Path(cache_root) if cache_root else study.ROOT/"build/meridian-atlas-cache"
    blob,report = _atlas(level,cache)
    definitions = (
        "/* Generated by tools/meridian_shadow_atlas.py. Sector 0 faces -Z at the reference point. */\n"
        f"#define DL_ATLAS_BYTES {len(blob)}\n"
        f"#define DL_ATLAS_CRC32 UINT32_C(0x{crc32(blob):08x})\n"
        f"#define DL_ATLAS_CI8_OFFSET {I4_BYTES}u\n"
        f"#define DL_ATLAS_LIGHT_YAW ({math.atan2(DX,DZ):.10f}f)\n"
        f"#define DL_ATLAS_LIGHT_DIST {math.hypot(DX,DZ):.10f}f\n"
        f"#define DL_ATLAS_S0 ({study.ALONG[0]}f)\n"
        f"#define DL_ATLAS_S1 {study.ALONG[1]}f\n"
        f"#define DL_ATLAS_T0 ({study.ACROSS[0]}f)\n"
        f"#define DL_ATLAS_T1 {study.ACROSS[1]}f\n"
    )
    cook_lighting.atomic(binary,blob)
    cook_lighting.atomic(header,definitions.encode("ascii"))
    return report
