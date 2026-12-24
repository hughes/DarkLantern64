"""Build a flat Thumb image of the room processor for instruction tracing."""
import hashlib
from pathlib import Path
import shutil
import subprocess

BASE = 0x10000
SOURCE = Path(__file__).resolve().parent

# Keep Clang's own stdint.h and stddef.h. These are the only other headers
# needed by room.c, so this build does not depend on an embedded C library.
SHIMS = {
    "math.h": "".join(f"#define {name} __builtin_{name}\n"
                      for name in ("sqrtf", "fminf", "fmaxf", "fabsf", "isfinite")),
    "string.h": """#include <stddef.h>
static inline void *memset(void *dst, int value, size_t count) {
    unsigned char *p = dst;
    while (count--) *p++ = (unsigned char)value;
    return dst;
}
""",
    "room.ld": f"""ENTRY(dl_room_render)
SECTIONS {{
    .text {BASE:#x} : {{ *(.text*) *(.rodata*) }}
    /DISCARD/ : {{ *(.ARM.exidx*) *(.ARM.extab*) }}
}}
""",
}


def compile_room(directory: Path, core: str, voices: int) -> tuple[bytes, dict[str, int], dict]:
    if core not in ("cortex-m33", "cortex-m7") or type(voices) is not int or voices < 1:
        raise ValueError("Expected cortex-m33 or cortex-m7 and a positive voice count")
    directory.mkdir(parents=True, exist_ok=True)

    def run(tool, *args):
        exe = shutil.which(tool)
        if not exe:
            raise FileNotFoundError(f"Missing {tool} on PATH. Install LLVM with LLD.")
        return subprocess.check_output([exe, *args], cwd=directory, text=True)

    for name, text in SHIMS.items():
        (directory / name).write_bytes(text.encode("ascii"))
    flags = ["--target=arm-none-eabi", f"-mcpu={core}", "-mthumb", "-mfpu=fpv5-sp-d16",
             "-mfloat-abi=hard", "-std=c99", "-O2", "-ffreestanding", "-fno-math-errno",
             "-DDL_ROOM_PROFILE", f"-DDL_ROOM_VOICES={voices}", "-I."]
    run("clang", *flags, "-c", SOURCE / "room.c", "-o", "room.o")
    run("ld.lld", "-T", "room.ld", "room.o", "-o", "room.elf")
    run("llvm-objcopy", "-O", "binary", "room.elf", "room.bin")
    image = (directory / "room.bin").read_bytes()
    symbols = {}
    for row in run("llvm-nm", "--defined-only", "--extern-only", "room.elf").splitlines():
        address, kind, name = row.split()
        if kind == "T" and name.startswith("dl_room_"):
            symbols[name] = int(address, 16) & ~1
    required = {"dl_room_size", "dl_room_reset", "dl_room_event", "dl_room_render",
                "dl_room_active", "dl_room_capacity"}
    if not required <= symbols.keys() or any(not BASE <= addr < BASE + len(image) for addr in symbols.values()):
        raise ValueError("Missing or out-of-image room processor entry point")
    files = [SOURCE / "room.c", SOURCE / "room.h", *(directory / name for name in SHIMS)]
    metadata = dict(compiler_version=run("clang", "--version").splitlines()[0], flags=flags,
                    core=core, voices=voices, base=BASE, image_bytes=len(image), symbols=symbols,
                    image_sha256=hashlib.sha256(image).hexdigest(),
                    source_sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    return image, symbols, metadata
