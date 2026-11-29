#!/usr/bin/env python3
"""Generate native C++ for VU1 microcode blocks.

The runtime logs every static VU1 block it runs without a native version when
PS2X_VU1_BLOCKLOG=<file> is set (the game, or vu1_replay over captures). This
turns one or more such logs into C++: each block becomes a function that runs
its pairs with the instruction words as template constants, so the decode and
dispatch fold away (semantics come from include/runtime/ps2_vu1_fastops.h and
the interpreter, so results are identical; check with tools/vu1_check.sh).

    python port/tools/vu1gen.py runs/vu1blocks/*.vbl

Writes recomp/xenosaga_vu1_blocks.cpp and copies it into
PS2Recomp/ps2xRuntime/src/runner (assemble.py also copies it). The output is
derived from game code: never commit it.
"""
import shutil
import os
import struct
import sys
from pathlib import Path

ROOT = Path(os.environ.get("XS_ROOT", Path(__file__).resolve().parents[2]))
OUT = ROOT / "recomp" / "xenosaga_vu1_blocks.cpp"
RUNNER = Path(os.environ.get("PS2RECOMP", ROOT / "PS2Recomp")) / "ps2xRuntime" / "src" / "runner"


def read_logs(paths):
    blocks = {}
    for path in paths:
        data = Path(path).read_bytes()
        i = 0
        while i < len(data):
            offset = i
            if i + 20 > len(data):
                raise SystemExit(f"{path}: truncated VBL header at {offset}")
            if data[i:i + 4] != b"VBL1":
                raise SystemExit(f"{path}: bad VBL magic at {offset}")
            key, start, count = struct.unpack_from("<QII", data, i + 4)
            if not count or start + count > 0x4000 // 8:
                raise SystemExit(f"{path}: invalid VBL pair range at {offset}")
            i += 20
            if i + count * 9 > len(data):
                raise SystemExit(f"{path}: truncated VBL pairs at {offset}")
            pairs = []
            for _ in range(count):
                lower, upper, plain = struct.unpack_from("<IIB", data, i)
                pairs.append((lower, upper, plain))
                i += 9

            # Runtime hashes the start/count, then all instruction words, then
            # all classification bytes. The VBL stores the bytes interleaved.
            payload = (struct.pack("<II", start, count)
                       + b"".join(struct.pack("<II", lo, up) for lo, up, _ in pairs)
                       + bytes(plain for _, _, plain in pairs))
            actual = 1469598103934665603
            for byte in payload:
                actual = ((actual ^ byte) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
            if actual != key:
                raise SystemExit(f"{path}: VBL key mismatch at {offset}")
            previous = blocks.setdefault(key, (start, pairs))
            if previous != (start, pairs):
                raise SystemExit(f"{path}: conflicting VBL key at {offset}")
    return blocks


# Upper ops with a fast FMAC path (vu1fast::kFastOps): they always write MAC
# and status when dest != 0, fast or not.
FMAC_OPS = set(range(0x00, 0x10)) | set(range(0x18, 0x1C)) | {0x1C, 0x1E} | set(range(0x20, 0x2B)) | {0x2C, 0x2D}


def writes_mac(upper):
    op = upper & 0x3F
    if op >= 0x3C:
        op = (upper & 3) | ((upper >> 4) & 0x7C)  # ACC forms
        if op in (0x2F, 0x30):
            return False  # NOP
    return op in FMAC_OPS and ((upper >> 21) & 0xF) != 0


def reads_flags(lower, upper):
    # FCEQ..FMOR (lower opcodes 0x10-0x1C); not when the lower word is an I-bit immediate.
    return not (upper & 0x80000000) and 0x10 <= ((lower >> 25) & 0x7F) <= 0x1C


def is_branch(lower, upper):
    # B/BAL/JR/JALR/IBxx (lower opcodes 0x20-0x2F); not when the lower word is an I-bit immediate.
    return not (upper & 0x80000000) and 0x20 <= ((lower >> 25) & 0x7F) <= 0x2F


def is_fsset(lower, upper):
    # FSSET (lower opcode 0x15); not when the lower word is an I-bit immediate.
    return not (upper & 0x80000000) and ((lower >> 25) & 0x7F) == 0x15


def dead_flag_pairs(pairs):
    """Keep all issued flags so bounded returns expose the full pending ring."""
    return set()


def emit_block(key, start, pairs):
    lines = [
        f"// start pair {start} (pc 0x{start * 8:04x}), {len(pairs)} pairs",
        f"bool b_{key:016x}(VU1Interpreter &vu, const VU1Interpreter::StaticBlock &b, uint32_t s, uint32_t cs,",
        "                       uint8_t *d, uint32_t ds, GS &gs, PS2Memory *m)",
        "{",
        "    const uint64_t e = F::cycle(vu);",
        "    bool ended = false;",
    ]
    dead = dead_flag_pairs(pairs)
    for i, (lower, upper, plain) in enumerate(pairs):
        # After the first pair of the block, vf0/vi0 only need restoring after
        # pairs that can write them (F::plainEndC decides that at compile time).
        end = "F::plainEnd(vu);" if i == 0 else f"F::plainEndC<0x{upper:08x}u, 0x{lower:08x}u>(vu);"
        endKeep = "F::plainEndKeepBackup(vu);" if i == 0 else f"F::plainEndKeepBackupC<0x{upper:08x}u, 0x{lower:08x}u>(vu);"
        if i > 0:
            lines.append(f"    F::step(vu, e + b.offsets[{i}]);")
        if plain & 8 and i + 1 < len(pairs) and not is_branch(*pairs[i + 1][:2]):
            # Shadow / branch-VI pair whose next pair is not a branch: the
            # branch-VI backup would never be read, so skip recording it.
            lines.append(f"    F::pairNB<0x{upper:08x}u, 0x{lower:08x}u{', true' if i in dead else ''}>(vu, F::decoded(vu, s + {i}u), d, ds, gs, m);")
            lines.append("    " + end)
            continue
        if plain == 0 or plain & 8:
            # Branch / E / D / T / I-bit / last pair (0), or a pair needing the
            # shadow or branch-VI handling (8): full pair logic, constant words.
            lines.append(f"    F::pair<0x{upper:08x}u, 0x{lower:08x}u{', true' if i in dead else ''}>(vu, F::decoded(vu, s + {i}u), d, ds, gs, m);")
            if plain == 0:
                lines.append(f"    ended = F::finishPairC<0x{upper:08x}u, 0x{lower:08x}u>(vu, cs);")
            else:
                lines.append("    " + endKeep)
            continue
        parts = []
        if plain & 2:
            parts.append(f"F::upperC<0x{upper:08x}u{', true' if i in dead else ''}>(vu);")
        if plain & 4:
            parts.append(f"F::lowerC<0x{lower:08x}u, 0x{upper:08x}u>(vu, d, ds, gs, m);")
        parts.append(end)
        lines.append("    " + " ".join(parts))
    lines += ["    return F::finish(vu, b, e, ended);", "}", ""]
    return "\n".join(lines)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    blocks = read_logs(sys.argv[1:])
    keys = sorted(blocks)
    out = [
        "// Generated by port/tools/vu1gen.py from VU1 microcode the game ran.",
        "// Derived from game code: never commit or distribute this file.",
        '#include "runtime/ps2_vu1_fastops.h"',
        "",
        "namespace",
        "{",
        "using F = VU1FastOps;",
        "",
    ]
    for key in keys:
        start, pairs = blocks[key]
        out.append(emit_block(key, start, pairs))
    out.append("const VU1Interpreter::CompiledBlockEntry kBlocks[] = {")
    for key in keys:
        out.append(f"    {{0x{key:016x}ull, b_{key:016x}}},")
    out += [
        "};",
        "",
        "struct Register",
        "{",
        "    Register() { VU1Interpreter::registerCompatibleBlocks(kBlocks, sizeof(kBlocks) / sizeof(kBlocks[0])); }",
        "} g_register;",
        "}",
        "",
    ]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(out))
    if RUNNER.is_dir():
        shutil.copy2(OUT, RUNNER / OUT.name)
    total = sum(len(blocks[k][1]) for k in keys)
    print(f"{len(keys)} blocks, {total} pairs -> {OUT}")


if __name__ == "__main__":
    main()
