"""Trace the compiled mixer. Unicorn supplies control flow, never elapsed MCU cycles."""
from collections import Counter
import struct

import capstone as cs
import unicorn as uc
from unicorn import arm_const as reg

from .arm_build import BASE, compile_room

STATE = 0x20000000
OUTPUT = STATE + 0x10000
STACK = STATE + 0x20000
STOP = BASE + 0xffe0
MODELS = {"cortex-m33": reg.UC_CPU_ARM_CORTEX_M33, "cortex-m7": reg.UC_CPU_ARM_CORTEX_M7}


def classify(decoder, code, address):
    """Charge all instruction slots in a visited block, even predicated-off IT slots."""
    counts = Counter()
    end = address
    for ins in decoder.disasm(code, address):
        end += ins.size
        counts["slots"] += 1
        op = decoder.insn_name(ins.id)
        if op.startswith(("ldr", "str", "vldr", "vstr")):
            counts["memory"] += 1
            if op in ("ldrd", "strd") or ins.op_str.startswith("d"):
                counts["extra_words"] += 1
        elif op.startswith(("ldm", "stm", "vldm", "vstm", "push", "pop", "vpush", "vpop")):
            counts["memory"] += 1
            regs = ins.op_str.partition("{")[2].partition("}")[0].split(", ")
            counts["extra_words"] += sum(2 if r.startswith("d") else 1 for r in regs) - 1
        elif op in ("b", "bx", "bl", "blx", "cbz", "cbnz", "tbb", "tbh"):
            counts["branches"] += 1
        elif op in ("vdiv", "vsqrt"):
            counts[op] += 1
        elif op in ("vfma", "vfms", "vfnma", "vfnms", "vmla", "vmls", "vnmla", "vnmls"):
            counts["mac"] += 1
        elif op.startswith("v"):
            counts["other_fp"] += 1
    if end != address + len(code):
        raise RuntimeError(f"Undecoded Arm instruction at {end:#x}")
    return counts


class ArmRoom:
    def __init__(self, directory, core, voices):
        self.image, self.symbols, self.metadata = compile_room(directory, core, voices)
        if len(self.image) >= STOP - BASE:
            raise ValueError("Image too big for trace arena")
        self.cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_MCLASS | uc.UC_MODE_THUMB)
        self.cpu.ctl_set_cpu_model(MODELS[core])
        self.cpu.mem_map(BASE, 65536, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        self.cpu.mem_write(BASE, self.image)
        self.cpu.mem_map(STATE, STACK - STATE, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        self.cpu.reg_write(reg.UC_ARM_REG_C1_C0_2, 0xf << 20)  # CP10 and CP11, hardware FP
        self.cpu.reg_write(reg.UC_ARM_REG_SP, STACK)
        self.decoder = cs.Cs(cs.CS_ARCH_ARM, cs.CS_MODE_THUMB | cs.CS_MODE_MCLASS | cs.CS_MODE_V8)
        self.costs = {}
        self.visits = Counter()
        self.cpu.hook_add(uc.UC_HOOK_BLOCK, self._visit)
        self.size = self._call("size")
        if self._call("capacity") != voices or not 0 < self.size <= OUTPUT - STATE:
            raise ValueError("Invalid compiled voice capacity or state size")

    def _visit(self, cpu, address, size, data):
        if address != STOP:
            self.visits[address, size] += 1

    def _call(self, name, r0=0, r1=0, r2=0):
        cpu = self.cpu
        cpu.reg_write(reg.UC_ARM_REG_R0, r0)
        cpu.reg_write(reg.UC_ARM_REG_R1, r1)
        cpu.reg_write(reg.UC_ARM_REG_R2, r2)
        cpu.reg_write(reg.UC_ARM_REG_LR, STOP | 1)
        cpu.emu_start(self.symbols["dl_room_" + name] | 1, STOP, timeout=10_000_000)
        if cpu.reg_read(reg.UC_ARM_REG_PC) != STOP or cpu.reg_read(reg.UC_ARM_REG_SP) != STACK:
            raise RuntimeError(f"Arm {name} timed out or did not return cleanly")
        return cpu.reg_read(reg.UC_ARM_REG_R0)

    def counts(self):
        totals = Counter()
        for key, visits in self.visits.items():
            if key not in self.costs:
                address, size = key
                offset = address - BASE
                if offset < 0 or size <= 0 or offset + size > len(self.image):
                    raise RuntimeError("Execution outside room image")
                self.costs[key] = classify(self.decoder, self.image[offset:offset + size], address)
            for op, count in self.costs[key].items():
                totals[op] += visits * count
        self.visits.clear()
        return totals

    def reset(self, preset):
        self._call("reset", STATE, preset)
        self.visits.clear()  # One-time initialization is outside the audio callback.

    def trigger(self, kind, strength, pan, distance, blocked):
        # AAPCS hard-float uses separate register sequences for integer and float arguments.
        for index, x in enumerate((strength, pan, distance)):
            self.cpu.reg_write(reg.UC_ARM_REG_S0 + index, struct.unpack("<I", struct.pack("<f", x))[0])
        self._call("event", STATE, kind, blocked)
        events = self.counts()
        active = self._call("active", STATE)
        self.visits.clear()  # Exclude the profiling-only observer.
        return events, active

    def render(self, frames):
        if not 1 <= frames <= 1024:
            raise ValueError("Expected 1..1024 frames")
        self._call("render", STATE, OUTPUT, frames)
        return bytes(self.cpu.mem_read(OUTPUT, frames * 4)), self.counts()
