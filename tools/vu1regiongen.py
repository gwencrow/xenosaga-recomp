#!/usr/bin/env python3
"""Register-local VU1 region generator (opt-in at run time with PS2X_VU1_REGIONS=1).

Writes the native-block TU: every VBL block exactly as frozen F's G012 generator emits it (vu1gen_G12.emit_block),
plus multi-block *regions*. A region is registered under its head block's key (opt-in: PS2X_VU1_REGIONS=1 at
process start; otherwise the TU registers exactly F's table). It runs the head and then follows the dynamic
successor through member blocks while each internal boundary satisfies F's scheduler-loop conditions:
  * statically proved: successor static entry (live-in readiness, FDIV) from F's own schedules (dataflow below);
  * checked at region entry: microcode identity of all members, readiness of externally-sourced live-ins,
    FDIV state, idle write pipelines, VU data pointer/size;
  * checked at the boundary at run time: successor pc, budget (loop condition and block fit), stop request,
    XGKICK activity for kick blocks.
Anything else exits at the block boundary with F's exact post-block state and returns to F's loop.

Usage (same CLI as vu1gen.py):
    XS_ROOT=<dir> python3 port/tools/vu1regiongen.py <vbl>...  -> <XS_ROOT>/recomp/xenosaga_vu1_blocks.cpp
The output is derived from game code: never commit or distribute it. See docs/VU1_REGIONS.md.
Environment:
    A07F_DUMP=<file>      F schedule dump of the VBL (else A07F_ANALYZE is run on the VBL)
    A07F_ANALYZE=<exe>    schedule analyzer built from port/tools/vu1analyze.cpp (needed without A07F_DUMP)
    A07F_SUCC=<f1:f2..>   successor traces (training captures) -> trace-driven regions; else static successors
    A07F_MODE=RG|RL       RL: single-block regions only (attribution); default RG
    A07F_NEG=<name>       isolated negative-control fault injection (see NEGATIVE below)
    A07F_REPORT=<file>    region report (members, edges, guards, rejections)
"""
import importlib.util
import os
import struct
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from vu1dumpparse import parse, parse_succ  # noqa: E402

G12 = HERE / 'vu1gen.py'  # the block generator: every non-region block is emitted exactly as vu1gen.py emits it
ANALYZE = os.environ.get('A07F_ANALYZE', '')
ROOT = Path(os.environ.get('XS_ROOT', '.'))
OUT = ROOT / 'recomp' / 'xenosaga_vu1_blocks.cpp'
MODE = os.environ.get('A07F_MODE', 'RG')
NEG = os.environ.get('A07F_NEG', '')
GEN_VERSION = 'regiongen-a07fr2-1'  # = regiongen-a07f-4 + audit patch 0002 via G12 copy
# A07F-R3 options (all off by default: the output is then byte-identical to the A07F-R2 generator's):
#   A07FR3_CHECKED=1  internal edges whose static entry cannot be proved are kept and checked at run time with F's own
#                     staticEntryOk condition (instead of being dropped from the region).
#   A07FR3_BRIDGE=1   dynamic-pair bridge: where F's static attempt of block X fails at a region boundary, F runs X's
#                     first pair on its dynamic path and continues with the block Y at X.start+1. The region runs that
#                     exact step natively (calculatePairReadyCycle stall, the pair, markPairWrites, advanceOneCycle) and
#                     continues into Y after Y's run-time entry check. Implies A07FR3_CHECKED.
#   A07FR3_FLAGS=1    semantic flag contract (reports/FLAG_EQUIVALENCE_CONTRACT.md): an FMAC flag entry E1 is not
#                     materialised (its Z/S sticky bits are carried to the next status-writing entry, F's original
#                     dead-flag mechanism) when, inside the same static block, a later FMAC E2 writes MAC and status,
#                     no pair from E1 to E2 is FSSET, no flag-reading pair issues in [ready(E1), ready(E2)), and
#                     ready(E2) <= block length (the whole invisibility window lies inside the block). Breaks the old
#                     strict raw-ring contract by design; validated under the canonical contract.
R3_BRIDGE = os.environ.get('A07FR3_BRIDGE') == '1'
R3_CHECKED = R3_BRIDGE or os.environ.get('A07FR3_CHECKED') == '1'
R3_FLAGS = os.environ.get('A07FR3_FLAGS') == '1'
#   A07FR3_NATDIV=1   DIV and WAITQ inside regions run natively (execLower case 0x38 + queueQ / no-op) instead of
#                     through the interpreter slow path. Same operations on the same values.
R3_NATDIV = os.environ.get('A07FR3_NATDIV') == '1'
R3 = R3_CHECKED
# A07F-R4 options (all off by default: the output is then byte-identical to the A07F-R3 generator's):
#   A07FR4_XFLAGS=1   cross-block deferred flag materialisation (FLAG_EQUIVALENCE_CONTRACT.md section 5): the last
#                     inline flag-ring entry of a region member block, if it is a status-writing fast FMAC, is held in
#                     locals; a direct internal successor whose first inline ring entry is a status-writing fast FMAC
#                     with its whole invisibility window inside that block and no flag read / FSSET from it to the end
#                     of the window folds it into the dead-sticky bits (as A07FR3_FLAGS does inside a block); every
#                     other path (interpreter call, cold step, bridge, non-absorbing block, region exit) writes it
#                     into the ring first. Requires A07FR3_FLAGS and the R4 region header (apply_r4hdr.py).
R4_XFLAGS = os.environ.get('A07FR4_XFLAGS') == '1'
#   A07FR4_LIMIT=1    the scheduler-interaction test between pairs and at block end, xga | (c >= nc), becomes one
#                     compare c >= lim with lim = xga ? 0 : nc, recomputed wherever nc or xga can change (after every
#                     interpreter call and the native DIV). Identical behaviour, fewer instructions per pair.
#   A07FR4_LIMIT=2    as 1, and the per-pair test (e + off) >= lim becomes off >= rem with rem = lim > e ? lim - e : 0
#                     (unsigned), recomputed at every block entry and wherever lim changes (e is constant inside a block).
R4_LIMIT = os.environ.get('A07FR4_LIMIT') in ('1', '2')
R4_LIMIT2 = os.environ.get('A07FR4_LIMIT') == '2'
REM = ' rem = lim > e ? lim - e : 0u;' if R4_LIMIT2 else ''
#   A07FR4_RSTORE=1   finishStaticBlock's readiness-table stores are written on each outgoing path of a block end;
#                     on a proven internal edge the stores the successor block overwrites lane for lane are skipped
#                     (nothing reads the tables between the two block ends). Off in OBS builds (they observe the
#                     tables at every block end).
R4_RSTORE = os.environ.get('A07FR4_RSTORE') == '1' and os.environ.get('A07F_OBSERVE') != '1'
if R3 or R3_FLAGS or R3_NATDIV:
    GEN_VERSION = 'regiongen-a07fr3-1' + ('-bridge' if R3_BRIDGE else '-checked' if R3_CHECKED else '') + \
        ('-flags' if R3_FLAGS else '') + ('-natdiv' if R3_NATDIV else '')
if R4_XFLAGS:
    assert R3_FLAGS, 'A07FR4_XFLAGS needs A07FR3_FLAGS'
    GEN_VERSION += '-r4xflags'
if R4_LIMIT:
    GEN_VERSION += '-r4limit' + ('2' if R4_LIMIT2 else '')
if os.environ.get('A07FR4_RSTORE') == '1':
    GEN_VERSION += '-r4rstore'
if os.environ.get('A07FR4_SUPP_HEADS') == '1':
    GEN_VERSION += '-r4supphead'
elif os.environ.get('A07FR4_SUPP_HEADS') == '2':
    GEN_VERSION += '-r4supphead2'
XSTATS = {'defer': 0, 'absorb': 0, 'regions': 0}
# A07F-R4 STATS-only per-exit-site counters (A07F_STATS=1 builds; never timed, never candidates)
SITE_STATS = os.environ.get('A07F_STATS') == '1' and os.environ.get('A07FR4_SITE_STATS') == '1'
SITES = []
REGION_BRIDGES = {}   # A07F-R4: head -> bridges private to that region (supplementary heads)
FLAG_SCHED = {}   # tuple(pairs) -> (offsets, length), filled from the dump when A07FR3_FLAGS=1


def r3_dead_flag_pairs(pairs):
    """A07F-R3 window-safe dead flag entries (see A07FR3_FLAGS); needs F's schedule of the block."""
    sched = FLAG_SCHED.get(tuple(pairs))
    if sched is None:
        return set()
    off, length = sched
    n = len(pairs)
    dead = set()
    for k1 in range(n):
        lo1, up1, _ = pairs[k1]
        if not g12.writes_mac(up1):
            continue
        k2 = next((j for j in range(k1 + 1, n) if g12.writes_mac(pairs[j][1])), None)
        if k2 is None:
            continue
        r1, r2 = off[k1] + 4, off[k2] + 4
        if r2 > length:
            continue
        if any(g12.is_fsset(pairs[j][0], pairs[j][1]) for j in range(k1, k2 + 1)):
            continue
        if any(g12.reads_flags(pairs[j][0], pairs[j][1]) and r1 <= off[j] < r2 for j in range(n)):
            continue
        dead.add(k1)
    return dead

PIPE_FDIV, PIPE_EFU, PIPE_BRANCH, PIPE_XGKICK = 3, 4, 6, 7
REV4 = [0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15]  # DEST bits (x=8..w=1) -> component bits (x=1..w=8)
BRANCH_OPS = {0x20, 0x21, 0x24, 0x25, 0x28, 0x29, 0x2C, 0x2D, 0x2E, 0x2F}


def load_g12():
    spec = importlib.util.spec_from_file_location('vu1gen_G12', G12)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


g12 = load_g12()

# ---------------------------------------------------------------- instruction classification (mirrors fastops)
FAST = {}
for _i in range(4):
    FAST[0x00 + _i] = ('add', 'bc'); FAST[0x04 + _i] = ('sub', 'bc'); FAST[0x08 + _i] = ('madd', 'bc')
    FAST[0x0C + _i] = ('msub', 'bc'); FAST[0x18 + _i] = ('mul', 'bc')
FAST.update({0x1C: ('mul', 'q'), 0x1E: ('mul', 'i'), 0x20: ('add', 'q'), 0x21: ('madd', 'q'), 0x22: ('add', 'i'),
             0x23: ('madd', 'i'), 0x24: ('sub', 'q'), 0x25: ('msub', 'q'), 0x26: ('sub', 'i'), 0x27: ('msub', 'i'),
             0x28: ('add', 'vt'), 0x29: ('madd', 'vt'), 0x2A: ('mul', 'vt'), 0x2C: ('sub', 'vt'), 0x2D: ('msub', 'vt')})


def fld(i):
    return (i >> 21) & 15, (i >> 16) & 31, (i >> 11) & 31, (i >> 6) & 31   # dest, ft, fs, fd


def classify_upper(u):
    """-> (kind, dst) kind in nop|simple_mm|simple_cvt|fmac|generic; dst = VF reg, 'acc' or None."""
    op = u & 0x3F
    toacc = op >= 0x3C
    special = (u & 3) | ((u >> 4) & 0x7C)
    dest, ft, fs, fd = fld(u)
    if toacc and special in (0x2F, 0x30):
        return 'nop', None
    if toacc and special == 0x1F:
        return 'clip', None
    if not toacc:
        if (0x10 <= op <= 0x13) or op == 0x1D or op == 0x2B or (0x14 <= op <= 0x17) or op == 0x1F or op == 0x2F:
            return 'simple_mm', fd
    else:
        if 0x10 <= special <= 0x17 or special == 0x1D:
            return 'simple_cvt', ft
    fop = FAST.get(special if toacc else op)
    if fop:
        return 'fmac', ('acc' if toacc else fd)
    return 'generic', None


def upper_reads(u):
    """Registers execUpperGeneric may read/write (materialised around a slow call)."""
    dest, ft, fs, fd = fld(u)
    return {fs, ft, fd}


def lower_kind(l):
    if l in (0x00000000, 0x8000033C):
        return 'nop'
    oph = (l >> 25) & 0x7F
    funct = l & 0x3F
    f2 = (l & 3) | ((l >> 4) & 0x7C)
    if oph == 0x00: return 'lq'
    if oph == 0x01: return 'sq'
    if oph == 0x04: return 'ilw'
    if oph == 0x05: return 'isw'
    if oph in (0x08, 0x09): return 'iaddiu' if oph == 0x08 else 'isubiu'
    if oph == 0x40 and funct == 0x30: return 'iadd'
    if oph == 0x40 and funct == 0x31: return 'isub'
    if oph == 0x40 and funct == 0x32: return 'iaddi'
    if oph == 0x40 and funct == 0x34: return 'iand'
    if oph == 0x40 and funct == 0x35: return 'ior'
    if oph == 0x40 and funct >= 0x3C:
        return {0x30: 'move', 0x31: 'mr32', 0x34: 'lqi', 0x35: 'sqi', 0x3C: 'mtir', 0x3D: 'mfir'}.get(f2, 'generic')
    if oph in BRANCH_OPS:
        return 'branch'
    return 'generic'


def is_branch(lo, up):
    return not (up & 0x80000000) and ((lo >> 25) & 0x7F) in BRANCH_OPS


def imm11(l):
    v = l & 0x7FF
    return v - 0x800 if v & 0x400 else v


def f32_hex(bits):
    return f"R::bitsf(0x{bits:08x}u)"


def normalize_operand_bits(bits):
    e = bits & 0x7F800000
    if e == 0:
        return bits & 0x80000000
    if e == 0x7F800000:
        return (bits & 0x80000000) | 0x7F7FFFFF
    return bits


# ---------------------------------------------------------------- block facts
class BlockInfo:
    def __init__(self, b):
        self.b = b
        self.length = b.last + 1
        self.branch_pair = None
        self.ebit_pair = None
        self.reject = None
        for k, p in enumerate(b.pairs):
            if p.d or p.t:
                self.reject = 'D/T bit'
            if not p.i and is_branch(p.lower, p.upper):
                if self.branch_pair is not None:
                    self.reject = 'two branches'
                self.branch_pair = k
            if p.e:
                self.ebit_pair = k
            # upper writes VF0 and lower reads VF0 in the same pair (no shadow for vf0): unsupported
            kind, dst = classify_upper(p.upper)
            if dst == 0 and kind in ('fmac', 'simple_mm', 'simple_cvt') and not p.i:
                if any(r == 0 for r, _ in p.L.vfr):
                    self.reject = 'vf0 written and read in one pair'
            if kind == 'generic' and not p.i and fld(p.upper)[3] == 0 and any(r == 0 for r, _ in p.L.vfr):
                self.reject = 'vf0 generic write/read'
        if self.branch_pair is not None and self.branch_pair != b.count - 2:
            self.reject = 'branch not at count-2'
        if self.ebit_pair is not None and (self.ebit_pair != b.count - 2 or self.branch_pair is not None):
            self.reject = 'E-bit layout'
        self.dead = g12.dead_flag_pairs([(p.lower, p.upper, b.plain[k]) for k, p in enumerate(b.pairs)])
        # FDIV issues: (offset, latency)
        self.fdiv_issues = [(b.off[k], p.L.lat) for k, p in enumerate(b.pairs)
                            if not p.i and p.L.pipe == PIPE_FDIV and not p.L.wq]
        # EFU issues (queueP): entry ready at +lat, resource ready at +lat-1 (m_efuResourceReady)
        self.efu_issues = [(b.off[k], p.L.lat) for k, p in enumerate(b.pairs)
                           if not p.i and p.L.pipe == PIPE_EFU and not p.L.wp]
        end = (b.start + b.count) * 8
        self.fallthrough = 0 if end >= 0x4000 else end
        self.static_targets = set()
        self.dynamic_target = False
        if self.branch_pair is not None:
            p = b.pairs[self.branch_pair]
            oph = (p.lower >> 25) & 0x7F
            pc = (b.start + self.branch_pair) * 8
            if oph in (0x24, 0x25):
                self.dynamic_target = True
            else:
                self.static_targets.add((pc + 8 + imm11(p.lower) * 8) & 0x3FFF)
                if oph not in (0x20, 0x21):
                    self.static_targets.add(self.fallthrough)
        elif self.ebit_pair is None:
            self.static_targets.add(self.fallthrough)

    def last_upper_writer(self):
        """m_currentUpperInstruction after the block (None if no pair runs an upper through upperC)."""
        val = None
        for k, p in enumerate(self.b.pairs):
            pl = self.b.plain[k]
            if pl == 0 or (pl & 2) or (pl & 8):
                # upperC runs (generic, shadow/branch-VI and plain-upper pairs) and always sets it
                val = p.upper
        return val


# ---------------------------------------------------------------- A07F-R3 dynamic-pair bridge helpers
BRIDGES = {}          # (a, X, T) -> trace weight: at a's boundary, npc == X.start, F's static X refused -> D_X -> ... -> T
NEXT = {}             # X -> Y: the known block at X.start + 1 whose words are X's tail (F's next static attempt)


def bridge_chain(x, t):
    """Blocks x, NEXT[x], ... reaching t (F's successive static attempts after each dynamic pair), or None."""
    chain = [x]
    while chain[-1] in NEXT and len(chain) <= 16:
        nx = NEXT[chain[-1]]
        if nx == t:
            return chain
        chain.append(nx)
    return None


def bridge_pair_ok(p):
    """X's first pair runs as one dynamic step: no branch/E/D/T, no FDIV/EFU/XGKICK/WAITQ/WAITP, nothing reserved."""
    if p.e or p.d or p.t or p.U.res or p.L.res:
        return False
    if not p.i:
        if is_branch(p.lower, p.upper) or p.L.pipe in (PIPE_FDIV, PIPE_EFU, PIPE_BRANCH, PIPE_XGKICK) or p.L.wq or p.L.wp:
            return False
    if p.U.pipe not in (0, 1):
        return False
    return True


def bridge_ok(blocks, infos, x, y):
    bx, by = blocks[x], blocks[y]
    if x == y or infos[x].reject is not None or infos[y].reject is not None:
        return False
    if bx.start + 1 != by.start or bx.count != by.count + 1:
        return False
    if [(p.lower, p.upper) for p in bx.pairs[1:]] != [(p.lower, p.upper) for p in by.pairs]:
        return False
    return bridge_pair_ok(bx.pairs[0])


def lanes_to_comps(lanes):
    """F VfAccess lane bits (x=8 .. w=1) -> component indices."""
    return [c for c in range(4) if lanes & (8 >> c)]


# ---------------------------------------------------------------- region selection
def select_regions(blocks, infos, succ_paths):
    """-> list of (head, members(list), edges(set of (a,b)))."""
    regions = []
    if succ_paths:
        count, edges = parse_succ(succ_paths)
        min_edge = int(os.environ.get('A07F_MIN_EDGE', '40'))
        cand = {(a, b): n for (a, b), (n, g0, adj) in edges.items()
                if a in blocks and b in blocks and n >= min_edge and g0 == n and adj == n}
    else:
        count = {k: 1 for k in blocks}
        bystart = defaultdict(list)
        for k, b in blocks.items():
            bystart[b.start * 8].append(k)
        cand = {}
        for k, inf in infos.items():
            for t in inf.static_targets:
                if len(bystart.get(t, [])) == 1:
                    cand[(k, bystart[t][0])] = 1
    ok = {k for k, inf in infos.items() if inf.reject is None}
    cand = {e: n for e, n in cand.items() if e[0] in ok and e[1] in ok}
    if MODE == 'RL':
        cand = {}
    if R3_BRIDGE and succ_paths and MODE != 'RL':
        # A07F-R3 bridge candidates: a trace transition a -> Y with intervening dynamic pairs (gap) where a's static
        # successor pc is X.start, X is a known block at Y.start-1 whose tail is Y, and X's first pair qualifies.
        min_edge = int(os.environ.get('A07F_MIN_EDGE', '40'))
        bystart = defaultdict(list)
        for k, b in blocks.items():
            bystart[b.start].append(k)
        for k in blocks:
            for y in bystart.get(blocks[k].start + 1, []):
                if k not in NEXT and bridge_ok(blocks, infos, k, y):
                    NEXT[k] = y
        depth = int(os.environ.get('A07FR3_BRIDGE_DEPTH', '8'))
        for (a, y), (n, g0, adj_) in edges.items():
            if a not in ok or y not in ok or n - g0 < min_edge:
                continue
            for s in sorted(t // 8 for t in infos[a].static_targets):
                if not 1 <= blocks[y].start - s <= depth:
                    continue
                for x in bystart.get(s, []):
                    if bridge_chain(x, y):
                        BRIDGES[(a, x, y)] = n - g0
    # weakly connected components
    adj = defaultdict(set)
    for a, b in cand:
        adj[a].add(b); adj[b].add(a)
    for a, x, y in BRIDGES:
        adj[a].add(y); adj[y].add(a)
    seen = set()
    comps = []
    for n in sorted(adj):
        if n in seen:
            continue
        stack, comp = [n], set()
        while stack:
            x = stack.pop()
            if x in comp:
                continue
            comp.add(x)
            stack.extend(adj[x] - comp)
        seen |= comp
        comps.append(comp)
    used = set()
    for comp in comps:
        internal_in = defaultdict(int)
        for (a, b), n in cand.items():
            if a in comp and b in comp:
                internal_in[b] += n
        for (a, x, y), n in BRIDGES.items():
            if a in comp and y in comp:
                internal_in[y] += n
        remaining = set(comp)
        while remaining:
            head = max(sorted(remaining), key=lambda k: (count.get(k, 0) - internal_in[k], count.get(k, 0)))
            mem, stack = [], [head]
            while stack:
                x = stack.pop()
                if x in mem or x not in remaining:
                    continue
                mem.append(x)
                stack.extend(sorted(b for (a, b) in cand if a == x and b in remaining))
                stack.extend(sorted(y for (a, x2, y) in BRIDGES if a == x and y in remaining))
            es = {(a, b) for (a, b) in cand if a in mem and b in mem}
            remaining -= set(mem)
            if len(mem) >= 2 or any(a == b for a, b in es) or any(a in mem and y in mem for a, x2, y in BRIDGES):
                regions.append((head, mem, es))
                used |= set(mem)
    if succ_paths and os.environ.get('A07F_STATIC_EXTRA', '1') == '1' and MODE != 'RL':
        # blocks with no trace evidence (programs absent from the training captures): static successors only
        bystart = defaultdict(list)
        for k, b in blocks.items():
            bystart[b.start * 8].append(k)
        scand = {}
        for k, inf in infos.items():
            if k in used or count.get(k, 0) or inf.reject:
                continue
            for t in inf.static_targets:
                tk = bystart.get(t, [])
                if len(tk) == 1 and tk[0] not in used and not count.get(tk[0], 0) and infos[tk[0]].reject is None:
                    scand[(k, tk[0])] = 1
        sadj = defaultdict(set)
        for a, b in scand:
            sadj[a].add(b); sadj[b].add(a)
        sseen = set()
        for n in sorted(sadj):
            if n in sseen:
                continue
            stack, comp = [n], set()
            while stack:
                x = stack.pop()
                if x in comp:
                    continue
                comp.add(x)
                stack.extend(sadj[x] - comp)
            sseen |= comp
            remaining = set(comp)
            while remaining:
                indeg = {x: sum(1 for (a, b) in scand if b == x and a in remaining) for x in remaining}
                head = min(sorted(remaining), key=lambda x: (indeg[x], blocks[x].start))
                mem, stack = [], [head]
                while stack:
                    x = stack.pop()
                    if x in mem or x not in remaining:
                        continue
                    mem.append(x)
                    stack.extend(sorted(b for (a, b) in scand if a == x and b in remaining))
                es = {(a, b) for (a, b) in scand if a in mem and b in mem}
                remaining -= set(mem)
                if len(mem) >= 2 or any(a == b for a, b in es):
                    regions.append((head, mem, es))
                    used |= set(mem)
    supp = [x for x in os.environ.get('A07FR3_SUCC_SUPP', '').split(':') if x]
    if supp and MODE != 'RL':
        # A07F-R3 supplementary formation: traces that may only form regions from blocks no primary region uses
        # (the primary partition is left exactly as it is).
        min_edge = int(os.environ.get('A07F_MIN_EDGE', '40'))
        count2, edges2 = parse_succ(supp)
        free = {k for k in ok if k not in used}
        cand2 = {(a, b): n for (a, b), (n, g0, adj_) in edges2.items()
                 if a in free and b in free and n >= min_edge and g0 == n and adj_ == n}
        cand2_all = {(a, b): n for (a, b), (n, g0, adj_) in edges2.items()
                     if a in ok and b in ok and n >= min_edge and g0 == n and adj_ == n}
        br2_all = {}
        if R3_BRIDGE:
            bystart = defaultdict(list)
            for k, b in blocks.items():
                bystart[b.start].append(k)
            depth = int(os.environ.get('A07FR3_BRIDGE_DEPTH', '8'))
            for (a, y), (n, g0, adj_) in edges2.items():
                if a not in ok or y not in ok or n - g0 < min_edge:
                    continue
                for s in sorted(t // 8 for t in infos[a].static_targets):
                    if 1 <= blocks[y].start - s <= depth:
                        for x in bystart.get(s, []):
                            if bridge_chain(x, y):
                                br2_all[(a, x, y)] = n - g0
        br2 = {k: v for k, v in br2_all.items() if k[0] in free and k[2] in free}
        adj2 = defaultdict(set)
        for a, b in cand2:
            adj2[a].add(b); adj2[b].add(a)
        for a, x, y in br2:
            adj2[a].add(y); adj2[y].add(a)
        seen2 = set()
        for n0 in sorted(adj2):
            if n0 in seen2:
                continue
            stack, comp = [n0], set()
            while stack:
                x = stack.pop()
                if x in comp:
                    continue
                comp.add(x)
                stack.extend(adj2[x] - comp)
            seen2 |= comp
            internal_in = defaultdict(int)
            for (a, b), n in cand2.items():
                if a in comp and b in comp:
                    internal_in[b] += n
            for (a, x, y), n in br2.items():
                if a in comp and y in comp:
                    internal_in[y] += n
            remaining = set(comp)
            while remaining:
                head = max(sorted(remaining), key=lambda k: (count2.get(k, 0) - internal_in[k], count2.get(k, 0)))
                mem, stack = [], [head]
                while stack:
                    x = stack.pop()
                    if x in mem or x not in remaining:
                        continue
                    mem.append(x)
                    stack.extend(sorted(b for (a, b) in cand2 if a == x and b in remaining))
                    stack.extend(sorted(y for (a, x2, y) in br2 if a == x and y in remaining))
                es = {(a, b) for (a, b) in cand2 if a in mem and b in mem}
                remaining -= set(mem)
                bs = {k: v for k, v in br2.items() if k[0] in mem and k[2] in mem}
                if len(mem) >= 2 or any(a == b for a, b in es) or bs:
                    regions.append((head, mem, es))
                    used |= set(mem)
                    BRIDGES.update(bs)
    if supp and MODE != 'RL' and os.environ.get('A07FR3_SUPP_EXTEND') == '1':
        # A07F-R3 supplementary extension: supplementary trace edges / bridges leaving a region member extend that
        # region (heads unchanged; added members may also belong to other regions). At most EXTEND_MAX additions.
        cap = int(os.environ.get('A07FR3_EXTEND_MAX', '24'))
        okset = set(ok)
        dominant = os.environ.get('A07FR3_EXTEND_DOMINANT') == '1'
        for idx, (head, mem, es) in enumerate(list(regions)):
            if dominant and count2.get(head, 0) < count.get(head, 0):
                continue   # region mostly exercised by the primary workload: leave it exactly as formed
            mem, es = list(mem), set(es)
            added = 0
            changed = True
            while changed and added < cap:
                changed = False
                for (a, b), (n, g0, adj_) in sorted(edges2.items()):
                    if a in mem and b in okset and n >= min_edge and g0 == n and adj_ == n and (a, b) not in es:
                        if b not in mem:
                            if added >= cap:
                                continue
                            mem.append(b); added += 1
                        es.add((a, b)); changed = True
                for (a, x, y), n in sorted(br2_all.items()):
                    if a in mem and (a, x, y) not in BRIDGES:
                        if y not in mem:
                            if added >= cap:
                                continue
                            mem.append(y); added += 1
                        BRIDGES[(a, x, y)] = n; changed = True
            regions[idx] = (head, mem, es)
    if succ_paths and os.environ.get('A07FR2_REENTRY') == '1' and MODE != 'RL':
        # A07F-R2 C5b: re-entry heads. A trace-formed region is entered only at its head; a member that the traces
        # show entered from outside the region's candidate edges (>= A07F_MIN_EDGE times and >= 1/RATIO of its runs)
        # otherwise runs as plain F blocks until the next head. Give such a member its own (overlapping) region: the
        # members reachable from it over the same candidate edges. The usual dataflow then proves its entries.
        min_edge = int(os.environ.get('A07F_MIN_EDGE', '40'))
        ratio = int(os.environ.get('A07FR2_REENTRY_RATIO', '20'))
        heads_set = {h for h, _, _ in regions}
        extra = []
        for head, mem, es in list(regions):
            for m in mem:
                if m in heads_set:
                    continue
                internal = sum(cand.get((a, b), 0) for (a, b) in es if b == m)
                internal += sum(n for (a, x2, y), n in BRIDGES.items() if y == m and a in mem)
                ext = count.get(m, 0) - internal
                if ext < min_edge or ext * ratio < count.get(m, 0):
                    continue
                reach, stack = [], [m]
                while stack:
                    x = stack.pop()
                    if x in reach:
                        continue
                    reach.append(x)
                    stack.extend(sorted(b for (a, b) in es if a == x))
                    stack.extend(sorted(y for (a, x2, y) in BRIDGES if a == x and y in mem))
                esx = {(a, b) for (a, b) in es if a in reach and b in reach}
                if len(reach) >= 2 or any(a == b for a, b in esx) or any(a in reach and y in reach for a, x2, y in BRIDGES):
                    extra.append((m, reach, esx))
                    heads_set.add(m)
        regions += extra
    if supp and MODE != 'RL' and os.environ.get('A07FR4_SUPP_HEADS') in ('1', '2'):
        sh_v2 = os.environ.get('A07FR4_SUPP_HEADS') == '2'
        # A07F-R4 supplementary heads: a block that the supplementary traces run >= A07F_MIN_EDGE times but enter
        # mostly from outside every region that contains it (so F runs it, and the blocks after it, as plain F blocks
        # until the next head) gets its own region: the blocks reachable from it over the union of the primary and
        # supplementary candidate edges and bridges (at most A07FR4_SUPP_HEADS_MAX members). Existing regions,
        # heads and their bridges are left exactly as they are; the new region's bridges are its own.
        min_edge = int(os.environ.get('A07F_MIN_EDGE', '40'))
        cap = int(os.environ.get('A07FR4_SUPP_HEADS_MAX', '64'))
        heads_set = {h for h, _, _ in regions}
        all_edges = dict(cand)
        for e, n in cand2_all.items():
            all_edges[e] = all_edges.get(e, 0) + n
        all_br = dict(BRIDGES)
        for k, v in br2_all.items():
            all_br.setdefault(k, v)
        # exit-prone entries: a supplementary trace transition a -> b (>= min_edge, with or without dynamic pairs)
        # where a is outside every region, or some region containing a has neither the edge nor a bridge to b
        exitin = defaultdict(int)
        for (a, b), (n, g0, adj_) in edges2.items():
            if n < min_edge or b not in ok:
                continue
            holders = [(mem, es) for _, mem, es in regions if a in mem]
            # v1 (A07FR4_SUPP_HEADS=1, SH1/XS1/XSL1): a bridge a=>b anywhere counted as present in every holder;
            # v2 (=2): only in holders that contain b (where the region generator actually emits it)
            if sh_v2:
                lacks = lambda mem, es: (a, b) not in es and not (b in mem and any(a2 == a and y == b for (a2, x2, y) in BRIDGES))
            else:
                lacks = lambda mem, es: (a, b) not in es and not any(a2 == a and y == b for (a2, x2, y) in BRIDGES)
            if not holders or any(lacks(mem, es) for mem, es in holders):
                exitin[b] += n
        new = []
        for b0 in sorted(count2, key=lambda k: (-count2[k], k)):
            if b0 in heads_set or b0 not in ok or count2[b0] < min_edge or exitin[b0] < min_edge:
                continue
            reach, queue = [], [b0]
            while queue and len(reach) < cap:
                x = queue.pop(0)
                if x in reach:
                    continue
                reach.append(x)
                queue.extend(sorted(b for (a, b) in all_edges if a == x and b not in reach))
                queue.extend(sorted(y for (a, x2, y) in all_br if a == x and y not in reach and y in ok))
            esx = {(a, b) for (a, b) in all_edges if a in reach and b in reach}
            brx = {(a, x2, y): n for (a, x2, y), n in all_br.items() if a in reach and y in reach}
            if len(reach) >= 2 or any(a == b for a, b in esx) or brx:
                new.append((b0, reach, esx))
                REGION_BRIDGES[b0] = brx
                heads_set.add(b0)
                XSTATS['supp-heads'] = XSTATS.get('supp-heads', 0) + 1
        regions += new
    if MODE == 'RL':
        # single-block register-local form (no continuity across blocks): every hot supported block alone
        hot = sorted((k for k in ok if count.get(k, 0) >= int(os.environ.get('A07F_MIN_EDGE', '40'))),
                     key=lambda k: -count.get(k, 0))
        for k in hot:
            regions.append((k, [k], set()))
    return regions


# ---------------------------------------------------------------- dataflow: static proof of internal entries
def dataflow(blocks, infos, head, members, edges):
    """Iteratively drop internal edges whose successor static entry F might refuse.
    State per (kind, reg, comp): (rel_max or None, ext_possible); rel relative to the block entry, clamped at -1
    (ready at any later entry). FDIV: (rel or None, ext). Returns (edges, instate, minarr, rejected)."""
    rejected = []
    while True:
        reach, stack = set(), [head]
        while stack:
            x = stack.pop()
            if x in reach:
                continue
            reach.add(x)
            stack.extend(b for (a, b) in edges if a == x)
        edges = {(a, b) for (a, b) in edges if a in reach and b in reach}
        preds = defaultdict(list)
        for a, b in edges:
            preds[b].append(a)
        mem = [m for m in members if m in reach]
        instate = {m: None for m in mem}
        instate[head] = ({}, (None, True), (None, True), (None, True), True)   # (regs, fdiv, efuRes, efuEnt, extAll)

        def shift(st, L):
            return (None if st[0] is None else max(st[0] - L, -1), st[1])

        def outstate(m):
            regs, fd, er, ee, extall = instate[m]
            inf = infos[m]
            b = inf.b
            L = inf.length
            new = {}
            for key, (rel, ext) in regs.items():
                new[key] = (None if rel is None else max(rel - L, -1), ext)
            for (r, mask, offs) in b.finalvf:
                for c in range(4):
                    if mask >> c & 1:
                        new[('f', r, c)] = (max(offs[c] - L, -1), False)
            for (kind, r, lane, off) in b.finalw:
                key = ('i', r, 0) if kind == 1 else ('a', 0, lane)
                new[key] = (max(off - L, -1), False)
            if inf.fdiv_issues:
                o, lat = inf.fdiv_issues[-1]
                fd2 = (max(o + lat - L, -1), False)
            else:
                fd2 = shift(fd, L)
            if inf.efu_issues:
                o, lat = inf.efu_issues[-1]
                er2 = (max(o + max(lat - 1, 0) - L, -1), False)
                ent = max(o2 + lat2 for o2, lat2 in inf.efu_issues) - L
                prev = shift(ee, L)
                ee2 = (max(ent, -1) if prev[0] is None else max(prev[0], ent, -1), prev[1])
            else:
                er2, ee2 = shift(er, L), shift(ee, L)
            return new, fd2, er2, ee2, extall

        def m1(a, b):
            rel = a[0] if b[0] is None else (b[0] if a[0] is None else max(a[0], b[0]))
            return (rel, a[1] or b[1])

        def meet(s1, s2):
            if s1 is None:
                return s2
            r1, f1, er1, ee1, e1 = s1
            r2, f2, er2, ee2, e2 = s2
            keys = set(r1) | set(r2)
            r = {}
            for k in keys:
                a = r1.get(k, (None, e1))
                bb = r2.get(k, (None, e2))
                rel = a[0] if bb[0] is None else (bb[0] if a[0] is None else max(a[0], bb[0]))
                r[k] = (rel, a[1] or bb[1])
            return r, m1(f1, f2), m1(er1, er2), m1(ee1, ee2), e1 or e2

        changed = True
        it = 0
        while changed:
            changed = False
            it += 1
            assert it < 500, 'dataflow did not converge'
            for m in mem:
                acc = ({}, (None, True), (None, True), (None, True), True) if m == head else None
                for p in preds[m]:
                    if instate[p] is None:
                        continue
                    acc = meet(acc, outstate(p))
                if acc is not None and acc != instate[m]:
                    instate[m] = acc
                    changed = True
        bad = set()
        for (a, b) in edges:
            if instate[a] is None:
                continue
            regs, fd, er, ee, extall = outstate(a)
            sb = blocks[b]
            for (kind, r, lanes, off) in sb.livein:
                for c in range(4):
                    if not (lanes >> c & 1):
                        continue
                    key = ('f', r, c) if kind == 0 else (('i', r, 0) if kind == 1 else ('a', 0, c))
                    if kind == 1 and c > 0:
                        continue
                    rel = regs.get(key, (None, extall))[0]
                    if rel is not None and rel > off:
                        bad.add((a, b, f'livein {key} rel {rel} > {off}'))
            if sb.fdiv != 0xFFFF and fd[0] is not None and fd[0] > sb.fdiv:
                bad.add((a, b, f'fdiv rel {fd[0]} > {sb.fdiv}'))
            if sb.efuop != 0xFFFF and er[0] is not None and er[0] > sb.efuop:
                bad.add((a, b, f'efu resource rel {er[0]} > {sb.efuop}'))
            if sb.efuentry != 0xFFFF and ee[0] is not None and ee[0] > sb.efuentry:
                bad.add((a, b, f'efu entry rel {ee[0]} > {sb.efuentry}'))
        if not bad:
            break
        for a, b, why in sorted(bad):
            rejected.append((a, b, why))
            edges.discard((a, b))
    # minimal arrival (cycles from head entry) for external guards
    minarr = {head: 0}
    frontier = [head]
    while frontier:
        nxt = []
        for x in frontier:
            for (a, b) in edges:
                if a == x:
                    t = minarr[x] + infos[x].length
                    if b not in minarr or t < minarr[b]:
                        minarr[b] = t
                        nxt.append(b)
        frontier = nxt
    return edges, instate, minarr, rejected


def dataflow_r3(blocks, infos, head, members, edges, bridges):
    """A07F-R3 variant: nodes are member blocks and bridge steps ('D', X). No edge is dropped: an internal edge whose
    successor entry cannot be proved statically becomes a run-time checked edge (F's staticEntryOk condition, emitted
    in full). Bridge step D_X: entered when F's static attempt of X fails, lasts >= 1 cycle (stall + one pair), and
    leaves pair 0's writes at rel = latency - 1 relative to the next entry. Edges D_X -> Y are always run-time checked.
    Returns (proven, checked, bridges, instate, minarr, rejected)."""
    D = lambda x: ('D', x)
    mset = set(members)
    dset = set()
    for a, x, t in bridges:
        dset |= set(bridge_chain(x, t))
    succ = defaultdict(set)
    for a, b in edges:
        succ[a].add(b)
    for a, x, t in bridges:
        succ[a].add(D(x))
    for d in dset:
        y = NEXT[d]
        if y in mset:
            succ[D(d)].add(y)
        if y in dset:
            succ[D(d)].add(D(y))
    reach, stack = set(), [head]
    while stack:
        n = stack.pop()
        if n in reach:
            continue
        reach.add(n)
        stack.extend(succ[n])
    edges = {(a, b) for (a, b) in edges if a in reach and b in reach}
    bridges = {(a, x, t) for (a, x, t) in bridges if a in reach}
    nodes = [m for m in members if m in reach] + sorted(n for n in reach if isinstance(n, tuple))
    preds = defaultdict(list)
    for a in reach:
        for b in succ[a]:
            if b in reach:
                preds[b].append(a)
    for k in preds:
        preds[k] = sorted(set(preds[k]), key=str)
    top = ({}, (None, True), (None, True), (None, True), True)
    instate = {n: None for n in nodes}
    instate[head] = top

    def shift(st, L):
        return (None if st[0] is None else max(st[0] - L, -1), st[1])

    def outstate(n):
        regs, fd, er, ee, extall = instate[n]
        new = {}
        if isinstance(n, tuple):
            p = blocks[n[1]].pairs[0]
            for key, (rel, ext) in regs.items():
                new[key] = (None if rel is None else max(rel - 1, -1), ext)
            # markPairWrites at the pair's cycle R; the next entry is R + 1
            if p.L.vfw[0] != 0 and p.suppress != p.L.vfw[0]:
                lat = p.L.vflat or p.L.lat
                for c in lanes_to_comps(p.L.vfw[1]):
                    new[('f', p.L.vfw[0], c)] = (max(lat - 1, -1), False)
            if p.U.vfw[0] != 0:
                lat = p.U.vflat or p.U.lat
                for c in lanes_to_comps(p.U.vfw[1]):
                    new[('f', p.U.vfw[0], c)] = (max(lat - 1, -1), False)
            if p.L.viw & 0xFFFE:
                lat = p.L.vilat or p.L.lat
                for r in range(1, 16):
                    if p.L.viw >> r & 1:
                        new[('i', r, 0)] = (max(lat - 1, -1), False)
            for c in lanes_to_comps(p.U.accw):
                new[('a', 0, c)] = (0, False)   # kAccForwardLatency 1 -> rel 0
            return new, shift(fd, 1), shift(er, 1), shift(ee, 1), extall
        inf = infos[n]
        b = inf.b
        L = inf.length
        for key, (rel, ext) in regs.items():
            new[key] = (None if rel is None else max(rel - L, -1), ext)
        for (r, mask, offs) in b.finalvf:
            for c in range(4):
                if mask >> c & 1:
                    new[('f', r, c)] = (max(offs[c] - L, -1), False)
        for (kind, r, lane, off) in b.finalw:
            key = ('i', r, 0) if kind == 1 else ('a', 0, lane)
            new[key] = (max(off - L, -1), False)
        if inf.fdiv_issues:
            o, lat = inf.fdiv_issues[-1]
            fd2 = (max(o + lat - L, -1), False)
        else:
            fd2 = shift(fd, L)
        if inf.efu_issues:
            o, lat = inf.efu_issues[-1]
            er2 = (max(o + max(lat - 1, 0) - L, -1), False)
            ent = max(o2 + lat2 for o2, lat2 in inf.efu_issues) - L
            prev = shift(ee, L)
            ee2 = (max(ent, -1) if prev[0] is None else max(prev[0], ent, -1), prev[1])
        else:
            er2, ee2 = shift(er, L), shift(ee, L)
        return new, fd2, er2, ee2, extall

    def m1(a, b):
        rel = a[0] if b[0] is None else (b[0] if a[0] is None else max(a[0], b[0]))
        return (rel, a[1] or b[1])

    def meet(s1, s2):
        if s1 is None:
            return s2
        r1, f1, er1, ee1, e1 = s1
        r2, f2, er2, ee2, e2 = s2
        r = {}
        for k in set(r1) | set(r2):
            a = r1.get(k, (None, e1))
            bb = r2.get(k, (None, e2))
            rel = a[0] if bb[0] is None else (bb[0] if a[0] is None else max(a[0], bb[0]))
            r[k] = (rel, a[1] or bb[1])
        return r, m1(f1, f2), m1(er1, er2), m1(ee1, ee2), e1 or e2

    changed, it = True, 0
    while changed:
        changed = False
        it += 1
        assert it < 500, 'dataflow did not converge'
        for n in nodes:
            acc = top if n == head else None
            for p in preds[n]:
                if instate[p] is None:
                    continue
                acc = meet(acc, outstate(p))
            if acc is not None and acc != instate[n]:
                instate[n] = acc
                changed = True
    proven, checked, rejected = set(), set(), []
    for (a, b) in sorted(edges):
        if instate[a] is None:
            continue
        regs, fd, er, ee, extall = outstate(a)
        sb = blocks[b]
        why = None
        for (kind, r, lanes, off) in sb.livein:
            for c in range(4):
                if not (lanes >> c & 1) or (kind == 1 and c > 0):
                    continue
                key = ('f', r, c) if kind == 0 else (('i', r, 0) if kind == 1 else ('a', 0, c))
                rel = regs.get(key, (None, extall))[0]
                if rel is not None and rel > off:
                    why = f'livein {key} rel {rel} > {off}'
        if sb.fdiv != 0xFFFF and fd[0] is not None and fd[0] > sb.fdiv:
            why = f'fdiv rel {fd[0]} > {sb.fdiv}'
        if sb.efuop != 0xFFFF and er[0] is not None and er[0] > sb.efuop:
            why = f'efu resource rel {er[0]} > {sb.efuop}'
        if sb.efuentry != 0xFFFF and ee[0] is not None and ee[0] > sb.efuentry:
            why = f'efu entry rel {ee[0]} > {sb.efuentry}'
        if why:
            checked.add((a, b))
            rejected.append((a, b, 'checked: ' + why))
        else:
            proven.add((a, b))
    # minimal arrival (cycles from head entry); a bridge step lasts at least one cycle
    length = lambda n: 1 if isinstance(n, tuple) else infos[n].length
    minarr = {head: 0}
    frontier = [head]
    while frontier:
        nxt = []
        for x in frontier:
            for b in succ[x]:
                if b not in reach:
                    continue
                t = minarr[x] + length(x)
                if b not in minarr or t < minarr[b]:
                    minarr[b] = t
                    nxt.append(b)
        frontier = nxt
    return proven, checked, bridges, instate, minarr, rejected, sorted(n[1] for n in reach if isinstance(n, tuple))


# ---------------------------------------------------------------- emission
class Emitter:
    def __init__(self, blocks, infos, rid, head, members, edges, instate, minarr, checked=frozenset(), bridges=frozenset(),
                 dnodes=()):
        self.blocks, self.infos = blocks, infos
        self.rid, self.head, self.members, self.edges = rid, head, members, set(edges) | set(checked)
        self.checked, self.bridges = set(checked), set(bridges)
        self.bxs = sorted(dnodes)
        self.instate, self.minarr = instate, minarr
        self.lines = []
        # registers held in locals: every VF/VI the region's ops read or write; written ones go back at exits
        vfr, vfw, vir, viw = set(), set(), set(), set()
        self.useacc = False
        allpairs = [p for m in members for p in blocks[m].pairs] + [blocks[x].pairs[0] for x in self.bxs]
        for m in [None]:
            for p in allpairs:
                dest, ft, fs, fd = fld(p.upper)
                kind, dst = classify_upper(p.upper)
                if kind != 'nop':
                    vfr |= {fs, ft}
                    self.useacc = True
                    if isinstance(dst, int):
                        vfw.add(dst)
                    if kind == 'generic' and (p.upper & 0x3F) < 0x3C:
                        vfr.add(fd); vfw.add(fd)
                if p.i:
                    continue
                lk = lower_kind(p.lower)
                l = p.lower
                vt, vs = (l >> 16) & 31, (l >> 11) & 31
                it, is_, id_ = (l >> 16) & 15, (l >> 11) & 15, (l >> 6) & 15
                if lk == 'nop':
                    continue
                if lk in ('lq', 'lqi'):
                    vfw.add(vt); vir.add(is_)
                    if lk == 'lqi': viw.add(is_)
                elif lk in ('sq', 'sqi'):
                    vfr.add(vs); vir.add(it)
                    if lk == 'sqi': viw.add(it)
                elif lk == 'ilw':
                    vir.add(is_); viw.add(it)
                elif lk == 'isw':
                    vir |= {is_, it}
                elif lk in ('iaddiu', 'isubiu', 'iaddi'):
                    vir.add(is_); viw.add(it)
                elif lk in ('iadd', 'isub', 'iand', 'ior'):
                    vir |= {is_, it}; viw.add(id_)
                elif lk in ('move', 'mr32'):
                    vfr.add(vs); vfw.add(vt)
                elif lk == 'mtir':
                    vfr.add(vs); viw.add(it)
                elif lk == 'mfir':
                    vir.add(is_); vfw.add(vt)
                elif lk == 'branch':
                    vir |= {is_, it}
                    if ((l >> 25) & 0x7F) in (0x21, 0x25): viw.add(it)
                else:
                    regs = {r for r, _ in p.L.vfr} | {p.L.vfw[0]}
                    vfr |= regs; vfw |= regs
                    vis = {r for r in range(1, 16) if (p.L.vir | p.L.viw) >> r & 1} | {it, is_, id_}
                    vir |= vis; viw |= vis
        for s_ in (vfr, vfw, vir, viw):
            s_.discard(0)
        self.vfregs = vfr | vfw
        self.viregs = vir | viw
        self.vfw, self.viw = vfw, viw
        self.defer, self.absorb, self.push_at_start, self.xflags, self.cur = {}, {}, set(), False, None
        self.transparent, self.carry = set(), set()
        if R4_XFLAGS:
            self.r4_xflags_plan()

    # ---- A07F-R4 cross-block deferred flag materialisation: static plan
    @staticmethod
    def _inline_ring(p):
        """'fmac' (fast FMAC writing MAC/status), 'clip', or None: the pair's inline flag-ring push in a region.
        (Generic uppers and every flag lower run in the interpreter after sync_out, which pushes a pending entry.)"""
        kind, dst = classify_upper(p.upper)
        if kind == 'clip':
            return 'clip'
        if kind == 'fmac' and g12.writes_mac(p.upper):
            return 'fmac'
        return None

    def r4_xflags_plan(self):
        for m in self.members:
            inf = self.infos[m]
            b = inf.b
            ring = [self._inline_ring(p) for p in b.pairs]
            # absorbing block: first inline ring push is a status-writing fast FMAC k2 whose invisibility window
            # ends inside the block, with no flag read / FSSET issued from k2 up to ready(k2)
            k2 = next((j for j, r in enumerate(ring) if r is not None), None)
            why = 'a:ok'
            if k2 is None:
                why = 'a:no-ring'
                if inf.ebit_pair is None:
                    self.transparent.add(m)
            elif ring[k2] != 'fmac':
                why = 'a:first-clip'
            else:
                r2 = b.off[k2] + 4
                if r2 > inf.length:
                    why = 'a:window-past-end'
                elif any(g12.reads_flags(b.pairs[j].lower, b.pairs[j].upper) for j in range(k2, b.count) if b.off[j] < r2):
                    why = 'a:read-in-window'
                else:
                    self.absorb[m] = k2
            XSTATS[why] = XSTATS.get(why, 0) + 1
            # deferring block: last inline ring push is a live (not intra-block dead) status-writing fast FMAC
            k1 = next((j for j in range(b.count - 1, -1, -1) if ring[j] is not None), None)
            why = 'd:candidate'
            if k1 is None:
                why = 'd:no-ring'
            elif ring[k1] != 'fmac':
                why = 'd:last-clip'
            elif k1 in inf.dead:
                why = 'd:dead'
            elif inf.ebit_pair is not None:
                why = 'd:ebit'
            else:
                self.defer[m] = k1
            XSTATS[why] = XSTATS.get(why, 0) + 1
        # Blocks without any inline ring push ('transparent') carry a pending entry unchanged: every interpreter
        # interaction inside them (cold step, slow path, flag lower) pushes it first, and they contain no exit.
        # Defer only where some internal path through transparent blocks reaches an absorbing block.
        succ = defaultdict(set)
        for (a, b2) in self.edges:
            succ[a].add(b2)
        if os.environ.get('A07FR4_XFLAGS_TRANSPARENT', '1') != '1':
            self.transparent = set()

        def reaches_absorb(m):
            seen, stack = set(), list(succ[m])
            while stack:
                x = stack.pop()
                if x in seen:
                    continue
                seen.add(x)
                if x in self.absorb:
                    return True
                if x in self.transparent:
                    stack.extend(succ[x])
            return False
        for m in list(self.defer):
            if not reaches_absorb(m):
                del self.defer[m]
        self.xflags = bool(self.defer)
        # blocks that may end with a pending entry: deferring blocks and transparent blocks reachable from them
        carry, stack = set(), list(self.defer)
        while stack:
            x = stack.pop()
            if x in carry:
                continue
            carry.add(x)
            stack.extend(y for y in succ[x] if y in self.transparent)
        self.carry = carry
        # blocks entered from a carrier that neither absorb nor carry: push at block start
        self.push_at_start = {b2 for (a, b2) in self.edges if a in carry and b2 not in self.absorb
                              and b2 not in self.transparent}
        if self.xflags:
            XSTATS['regions'] += 1
            XSTATS['defer'] += len(self.defer)
            XSTATS['absorb'] += sum(1 for (a, b2) in self.edges if a in carry and b2 in self.absorb)
            XSTATS['transparent-carriers'] = XSTATS.get('transparent-carriers', 0) + len(carry - set(self.defer))

    def xpush(self):
        return ('if (__builtin_expect(pend, 0)) { R::flagPush(vu, pcy, ppc, pmac, pst, pxs, fh, fc); pend = false; }'
                if self.xflags else '')

    def w(self, s):
        if SITE_STATS and 'A07F_EXIT(' in s:
            # A07F-R4 STATS-only: one counter per exit site (region, block label, reason)
            parts = s.split('A07F_EXIT(')
            out = parts[0]
            for p in parts[1:]:
                SITES.append((self.rid, getattr(self, 'curlabel', '?'), p.split(')')[0]))
                out += f'A07F_SITE({len(SITES) - 1}), A07F_EXIT(' + p
            s = out
        if s.startswith('L') or s.startswith('D'):
            self.curlabel = s.split(':')[0]
        self.lines.append(s)

    # register names
    def V(self, r):
        return 'R::vf0()' if r == 0 else f'v{r}'

    def N(self, r):
        return 'R::vf0()' if r == 0 else f'n{r}'

    def I(self, r):
        return '0' if r == 0 else f'i{r}'

    def sync_out(self):
        x = self.xpush()
        return (x + ' ' if x else '') + 'vu.m_flagHead = fh; vu.m_flagCount = fc; vu.m_deadSticky = dsk;'

    def sync_in(self):
        return ('fh = vu.m_flagHead; fc = vu.m_flagCount; dsk = vu.m_deadSticky; nc = vu.m_nextCommit; xga = vu.m_xgkick.active;'
                + (' lim = xga ? 0u : nc;' if R4_LIMIT else '') + REM)

    def due(self, cyc):
        """The scheduler-interaction test between pairs / at block end: xga | (cyc >= nc)."""
        return f'({cyc}) >= lim' if R4_LIMIT else f'xga | ({cyc} >= nc)'

    def store_vf(self, r):
        return '' if r == 0 else f'_mm_storeu_ps(vu.m_state.vf[{r}], v{r});'

    def load_vf(self, r):
        return '' if r == 0 else f'v{r} = _mm_loadu_ps(vu.m_state.vf[{r}]); n{r} = R::norm(v{r});'

    def materialize(self, pc_expr):
        out = []
        for r in sorted(self.vfw):
            if NEG == 'nodirty' and r == max(self.vfw):
                continue   # NEGATIVE: one dirty register never written back
            out.append(f'_mm_storeu_ps(vu.m_state.vf[{r}], v{r});')
        out.append('_mm_storeu_ps(vu.m_state.vf[0], R::vf0());')
        for r in sorted(self.viw):
            out.append(f'vu.m_state.vi[{r}] = i{r};')
        out.append('vu.m_state.vi[0] = 0;')
        if self.useacc:
            out.append('_mm_storeu_ps(vu.m_state.acc, acc);')
        out.append(f'vu.m_state.pc = {pc_expr};')
        out.append('vu.m_cycle = e; vu.m_state.cycles = e;')
        out.append(self.sync_out())
        out.append('vu.m_viBranchBackupValid = bkv; if (bkv) { vu.m_viBranchBackupReg = bkr; vu.m_viBranchBackupValue = bkval; }')
        out.append('vu.m_readyMax = rmax;')
        return ' '.join(out)

    def emit(self):
        b0 = self.blocks[self.head]
        R = self.rid
        w = self.w
        w(f'// region {R}: head {self.head:016x}, {len(self.members)} blocks, {len(self.edges)} internal edges')
        w(f'const R::CodeWord kCode{R}[] = {{')
        for m in self.members:
            b = self.blocks[m]
            for k, p in enumerate(b.pairs):
                w(f'    {{{b.start + k}u, 0x{p.lower:08x}u, 0x{p.upper:08x}u}},')
        for x in self.bxs:
            if x not in self.members:
                b = self.blocks[x]
                p = b.pairs[0]
                w(f'    {{{b.start}u, 0x{p.lower:08x}u, 0x{p.upper:08x}u}}, // bridge pair of {x:016x}')
        w('};')
        w(f'R::CodeCache gCode{R};')
        w(f'struct RTag{R} {{}};')
        w('}')
        w(f'template <> struct VU1RegionOps::Region<RTag{R}>')
        w('{')
        w('static bool run(VU1Interpreter &vu, const VU1Interpreter::StaticBlock &b, uint32_t s, uint32_t cs,')
        w('                uint8_t *d, uint32_t ds, GS &gs, PS2Memory *m)')
        w('{')
        guard = [('false' if NEG == 'epoch' else f'!R::codeOk(vu, kCode{R}, sizeof(kCode{R}) / sizeof(kCode{R}[0]), gCode{R})'),
                 'd != vu.m_activeVuData', 'ds != 0x4000u', 'cs != 0x4000u', '!R::writePipesIdle(vu)']
        w('    uint64_t e = vu.m_cycle;')
        # external readiness / FDIV guards
        ext = {}
        fdiv_ext = efu_res_ext = efu_ent_ext = None
        for mkey in self.members:
            if mkey == self.head or mkey not in self.minarr or self.instate.get(mkey) is None:
                continue
            regs, fd, er, ee, extall = self.instate[mkey]
            sb = self.blocks[mkey]
            if sb.efuop != 0xFFFF and er[1]:
                lim = self.minarr[mkey] + sb.efuop
                efu_res_ext = lim if efu_res_ext is None else min(efu_res_ext, lim)
            if sb.efuentry != 0xFFFF and ee[1]:
                lim = self.minarr[mkey] + sb.efuentry
                efu_ent_ext = lim if efu_ent_ext is None else min(efu_ent_ext, lim)
            for (kind, r, lanes, off) in sb.livein:
                for c in range(4):
                    if not (lanes >> c & 1):
                        continue
                    if kind == 1 and c > 0:
                        continue
                    key = ('f', r, c) if kind == 0 else (('i', r, 0) if kind == 1 else ('a', 0, c))
                    if regs.get(key, (None, extall))[1]:
                        lim = self.minarr[mkey] + off
                        ext[key] = min(ext.get(key, lim), lim)
            if sb.fdiv != 0xFFFF and fd[1]:
                lim = self.minarr[mkey] + sb.fdiv
                fdiv_ext = lim if fdiv_ext is None else min(fdiv_ext, lim)
        if NEG != 'noguard':
            rg = []
            for (kind, r, c), lim in sorted(ext.items()):
                arr = {'f': f'vu.m_vfReady[{r}][{c}]', 'i': f'vu.m_viReady[{r}]', 'a': f'vu.m_accReady[{c}]'}[kind]
                rg.append(f'{arr} > e + {lim}u')
            if rg and os.environ.get('A07FR2_GUARD_RMAX') == '1':
                # A07F-R2 C4a: every VF/VI/ACC ready cycle is <= m_readyMax (the invariant F's staticEntryOk uses), so
                # with m_readyMax <= e + min(lim) no readiness guard can be true; the per-lane checks run otherwise.
                lmin = min(ext.values())
                guard.append(f'(vu.m_readyMax > e + {lmin}u && (' + ' ||\n            '.join(rg) + '))')
            else:
                guard.extend(rg)
            if fdiv_ext is not None:
                guard.append(f'(vu.m_fdiv.valid && vu.m_fdiv.readyCycle > e + {fdiv_ext}u)')
            if efu_res_ext is not None:
                guard.append(f'vu.m_efuResourceReady > e + {efu_res_ext}u')
            if efu_ent_ext is not None:
                for k2 in range(2):
                    guard.append(f'(vu.m_efu[{k2}].valid && vu.m_efu[{k2}].readyCycle > e + {efu_ent_ext}u)')
        self.nguards = len(guard)
        w('#ifdef A07F_REGION_OBSERVE')
        w(f'    if (g_a07fRegionObserveSuspend) return b_{self.head:016x}(vu, b, s, cs, d, ds, gs, m);')
        w('#endif')
        w('    if (' + ' ||\n        '.join(guard) + ')')
        w('    {')
        w('        A07F_COUNT(guardFail, 1);')
        w(f'        return b_{self.head:016x}(vu, b, s, cs, d, ds, gs, m);')
        w('    }')
        w('    A07F_COUNT(entries, 1);')
        for r in sorted(self.vfregs):
            w(f'    __m128 v{r} = _mm_loadu_ps(vu.m_state.vf[{r}]), n{r} = R::norm(v{r});')
        if self.useacc:
            w('    __m128 acc = _mm_loadu_ps(vu.m_state.acc), nacc = R::norm(acc);')
        for r in sorted(self.viregs):
            w(f'    int32_t i{r} = vu.m_state.vi[{r}];')
        w('    uint32_t fh = vu.m_flagHead, fc = vu.m_flagCount, dsk = vu.m_deadSticky;')
        if self.xflags:
            w('    bool pend = false; uint32_t pmac = 0, pst = 0, pxs = 0, ppc = 0; uint64_t pcy = 0; // A07F-R4 deferred flag entry')
        if R4_RSTORE and R3:
            w('    uint64_t eb = 0; // A07F-R4 RSTORE')
        w('    uint64_t nc = vu.m_nextCommit, rmax = vu.m_readyMax;')
        if R4_LIMIT:
            w('    uint64_t lim = vu.m_xgkick.active ? 0u : nc; // A07F-R4: xga | (c >= nc)  <=>  c >= lim')
            if R4_LIMIT2:
                w('    uint64_t rem = 0; // A07F-R4: (e + off) >= lim  <=>  off >= rem, set at every block entry')
        w('    bool xga = vu.m_xgkick.active;')
        w('    const uint64_t bud = vu.m_regionBudgetEnd;')
        w('    bool bkv = vu.m_viBranchBackupValid; uint8_t bkr = vu.m_viBranchBackupReg; int32_t bkval = vu.m_viBranchBackupValue;')
        w('    uint32_t npc = 0, nblk = 0, npr = 0;')
        if NEG == 'dup':
            w('    uint32_t lastStart = 0;')
        w('    bool ended = false, tk = false;')
        w('    uint32_t tgt = 0;')
        w('    (void)tk; (void)tgt; (void)s;')
        w(f'    goto L{self.head:016x};')
        for mkey in self.members:
            self.emit_block(mkey)
        for x in self.bxs:
            self.emit_bridge(x)
        w('X:')
        w('    ' + self.materialize('(ended ? npc : lastStart)' if NEG == 'dup' else 'npc'))
        w(f'    if (nblk > 1u) vu.noteRegionBlocks(nblk - 1u, npr - {b0.count}u);')
        w('    A07F_COUNT(blocksIn, nblk); A07F_COUNT(pairsIn, npr);')
        w('    return ended;')
        w('}')
        w('};')
        w('namespace')
        w('{')
        w(f'bool r_{self.head:016x}(VU1Interpreter &vu, const VU1Interpreter::StaticBlock &b, uint32_t s, uint32_t cs,')
        w('                       uint8_t *d, uint32_t ds, GS &gs, PS2Memory *m)')
        w('{')
        w(f'    return VU1RegionOps::Region<RTag{R}>::run(vu, b, s, cs, d, ds, gs, m);')
        w('}')
        w('')
        return '\n'.join(self.lines)

    def emit_block(self, mkey):
        inf = self.infos[mkey]
        b = inf.b
        w = self.w
        w(f'L{mkey:016x}: // start pair {b.start} (pc 0x{b.start * 8:04x}), {b.count} pairs')
        if mkey in self.push_at_start:
            w(f'    {self.xpush()} // A07F-R4: non-absorbing successor of a deferring block')
        if R4_LIMIT2:
            w(f'   {REM}')
        self.cur = mkey
        w('    {')
        for k, p in enumerate(b.pairs):
            self.emit_pair(inf, k, p)
        w('    }')
        self.cur = None
        if R4_RSTORE and R3:
            self.emit_block_end_rs(mkey)
            return
        # ---- finishStaticBlock (readiness, readyMax) + advanceOneCycle
        if b.finalvf:
            w('    {')
            w('        const __m256i base = _mm256_set1_epi64x(static_cast<long long>(e));')
            for (r, mask, offs) in b.finalvf:
                ov = f'_mm256_setr_epi64x({offs[0]}, {offs[1]}, {offs[2]}, {offs[3]})'
                ptr = f'reinterpret_cast<__m256i *>(vu.m_vfReady[{r}].data())'
                if NEG == 'readiness' and r == b.finalvf[0][0]:
                    ov = f'_mm256_setr_epi64x({offs[0] + 1}, {offs[1] + 1}, {offs[2] + 1}, {offs[3] + 1})'
                if mask == 15:
                    w(f'        _mm256_storeu_si256({ptr}, _mm256_add_epi64(base, {ov}));')
                else:
                    lanes = ', '.join('-1' if mask >> c & 1 else '0' for c in range(4))
                    w(f'        _mm256_storeu_si256({ptr}, _mm256_blendv_epi8(_mm256_loadu_si256({ptr}), _mm256_add_epi64(base, {ov}), _mm256_setr_epi64x({lanes})));')
            w('    }')
        for (kind, r, lane, off) in b.finalw:
            if kind == 1:
                w(f'    vu.m_viReady[{r}] = e + {off}u;')
            else:
                w(f'    vu.m_accReady[{lane}] = e + {off}u;')
        w(f'    rmax = std::max(rmax, e + {b.finalmax}u);')
        lu = inf.last_upper_writer()
        if lu is not None:
            w(f'    vu.m_currentUpperInstruction = 0x{lu:08x}u;')
        w(f'    e += {inf.length}u;')
        w(f'    if (__builtin_expect({self.due("e")}, 0)) {{ {self.sync_out()} R::blockEnd(vu, e); {self.sync_in()} }}')
        w(f'    ++nblk; npr += {b.count}u;')
        if NEG == 'dup':
            w(f'    lastStart = {b.start * 8}u;')
        if inf.branch_pair is None:
            w(f'    npc = {inf.fallthrough}u;')
        w('#ifdef A07F_REGION_OBSERVE')
        if self.xflags:
            # A07F-R4: observe ring + deferred entry without consuming the deferred entry
            xf, self.xflags = self.xflags, False
            mat = self.materialize("npc")
            self.xflags = xf
            # R4 OBS fix (qual XSLR2-canon-full G5): with a full ring the peek cannot hold the entry; there the twin
            # materialises it exactly as the native push would (ringFull at the issue cycle) instead of dropping it.
            w(f'    {{ {mat} if (pend && fc >= VU1Interpreter::kMaxFlagEntries) {{ R::flagPush(vu, pcy, ppc, pmac, pst, pxs, fh, fc); pend = false; vu.m_flagHead = fh; vu.m_flagCount = fc; }} if (pend) R::flagPeek(vu, pcy, pmac, pst, pxs, fh, fc); if (g_a07fRegionObserve) g_a07fRegionObserve(vu, 0x{mkey:016x}ull, ended); vu.m_flagHead = fh; vu.m_flagCount = fc; }}')
        else:
            w(f'    {{ {self.materialize("npc")} if (g_a07fRegionObserve) g_a07fRegionObserve(vu, 0x{mkey:016x}ull, ended); }}')
        w('#endif')
        if inf.ebit_pair is not None:
            w('    A07F_EXIT(0); goto X;')
            return
        # ---- runScheduled boundary: loop condition, commit, successor static path
        # runScheduled: loop condition. Its 'm_cycle >= m_nextCommit' commit right after advanceOneCycle never
        # fires (commitReadyPipelines leaves every remaining deadline > now; XGKICK progress queues nothing).
        w('    if (vu.m_stopRequested || e >= bud) { A07F_EXIT(1); goto X; }')
        if R3:
            self.emit_succ_r3(mkey)
            return
        succs = sorted(bb for (a, bb) in self.edges if a == mkey)
        for sk in succs:
            sb = self.blocks[sk]
            cond = f'npc == {sb.start * 8}u'
            if NEG == 'successor':
                cond = 'true'
            fits = f'e + {sb.last + 1}u > bud'
            if NEG == 'budget':
                fits = 'false'
            xg = ' || xga' if sb.xgkick else ''
            if xg:
                w(f'    if ({cond}) {{ if ({fits}) {{ A07F_EXIT(3); goto X; }} if (xga) {{ A07F_EXIT(4); goto X; }} goto L{sk:016x}; }}')
            else:
                w(f'    if ({cond}) {{ if ({fits}) {{ A07F_EXIT(3); goto X; }} goto L{sk:016x}; }}')
        w('    A07F_EXIT(2); goto X;')

    # ---- A07F-R4 RSTORE: finishStaticBlock's readiness stores moved onto the outgoing paths
    def rs_items(self, b):
        """finishStaticBlock's readiness writes of block b: ('f', r, mask, offs) / ('i', r, off) / ('a', lane, off)."""
        items = [('f', r, mask, offs) for (r, mask, offs) in b.finalvf]
        for (kind, r, lane, off) in b.finalw:
            items.append(('i', r, off) if kind == 1 else ('a', lane, off))
        return items

    def rs_covered(self, item, sb):
        """True if block sb's own finishStaticBlock overwrites every lane the item writes."""
        if item[0] == 'f':
            m = 0
            for (r, mask, offs) in sb.finalvf:
                if r == item[1]:
                    m |= mask
            return item[2] & ~m == 0
        if item[0] == 'i':
            return any(kind == 1 and r == item[1] for (kind, r, lane, off) in sb.finalw)
        return any(kind != 1 and lane == item[1] for (kind, r, lane, off) in sb.finalw)

    def rs_stores(self, items):
        out = []
        for it in items:
            if it[0] == 'f':
                _, r, mask, offs = it
                ov = f'_mm256_setr_epi64x({offs[0]}, {offs[1]}, {offs[2]}, {offs[3]})'
                ptr = f'reinterpret_cast<__m256i *>(vu.m_vfReady[{r}].data())'
                base = '_mm256_set1_epi64x(static_cast<long long>(eb))'
                if mask == 15:
                    out.append(f'_mm256_storeu_si256({ptr}, _mm256_add_epi64({base}, {ov}));')
                else:
                    lanes = ', '.join('-1' if mask >> c & 1 else '0' for c in range(4))
                    out.append(f'_mm256_storeu_si256({ptr}, _mm256_blendv_epi8(_mm256_loadu_si256({ptr}), _mm256_add_epi64({base}, {ov}), _mm256_setr_epi64x({lanes})));')
            elif it[0] == 'i':
                out.append(f'vu.m_viReady[{it[1]}] = eb + {it[2]}u;')
            else:
                out.append(f'vu.m_accReady[{it[1]}] = eb + {it[2]}u;')
        return ' '.join(out)

    def emit_block_end_rs(self, mkey):
        """As emit_block's tail + emit_succ_r3, but the readiness stores (which nothing reads between a block end and
        the next block end on a proven internal edge: no exit, no entry check, the region's interpreter calls never
        read the tables) are written on every path except that, on a proven edge, the stores the successor's own
        finishStaticBlock overwrites lane for lane are skipped. Every exit, bridge and checked edge writes all."""
        inf = self.infos[mkey]
        b = inf.b
        w = self.w
        items = self.rs_items(b)
        full = self.rs_stores(items)
        w('    eb = e; // A07F-R4 RSTORE: block start for the deferred readiness stores')
        w(f'    rmax = std::max(rmax, e + {b.finalmax}u);')
        lu = inf.last_upper_writer()
        if lu is not None:
            w(f'    vu.m_currentUpperInstruction = 0x{lu:08x}u;')
        w(f'    e += {inf.length}u;')
        w(f'    if (__builtin_expect({self.due("e")}, 0)) {{ {self.sync_out()} R::blockEnd(vu, e); {self.sync_in()} }}')
        w(f'    ++nblk; npr += {b.count}u;')
        if inf.branch_pair is None:
            w(f'    npc = {inf.fallthrough}u;')
        if inf.ebit_pair is not None:
            w(f'    {full} A07F_EXIT(0); goto X;')
            return
        w(f'    if (vu.m_stopRequested || e >= bud) {{ {full} A07F_EXIT(1); goto X; }}')
        succs = sorted(bb for (a, bb) in self.edges if a == mkey)
        brs = {self.blocks[x].start: x for (a, x, y) in sorted(self.bridges) if a == mkey}
        used = set()
        for sk in succs:
            sb = self.blocks[sk]
            bx = brs.get(sb.start)
            if bx is not None:
                used.add(bx)
            fb = f'goto D{bx:016x};' if bx is not None else None
            w(f'    if (npc == {sb.start * 8}u) {{')
            w(f'        if (e + {sb.last + 1}u > bud) {{ {full} {fb or "A07F_EXIT(3); goto X;"} }}')
            if (mkey, sk) not in self.checked:
                if sb.xgkick:
                    w(f'        if (xga) {{ {full} {fb or "A07F_EXIT(4); goto X;"} }}')
                part = self.rs_stores([it for it in items if not self.rs_covered(it, sb)])
                XSTATS['rs-skipped'] = XSTATS.get('rs-skipped', 0) + sum(1 for it in items if self.rs_covered(it, sb))
                XSTATS['rs-items'] = XSTATS.get('rs-items', 0) + len(items)
                w(f'        {part} goto L{sk:016x};')
            else:
                w(f'        {full}')
                w(f'        if (!({self.entry_fail(sb)})) goto L{sk:016x};')
                w(f'        {fb or "A07F_EXIT(7); goto X;"}')
            w('    }')
        w(f'    {full}')
        for start, bx in sorted(brs.items()):
            if bx in used:
                continue
            xb = self.blocks[bx]
            w(f'    if (npc == {start * 8}u) {{')
            w(f'        if (e + {xb.last + 1}u <= bud && !({self.entry_fail(xb)})) {{ A07F_EXIT(8); goto X; }}')
            w(f'        goto D{bx:016x};')
            w('    }')
        w('    A07F_EXIT(2); goto X;')

    # ---- A07F-R3: run-time static entry checks and the dynamic-pair bridge
    def entry_fail(self, sb):
        """F's !staticEntryOk(block) at cycle e (liveIns, FDIV, EFU, XGKICK), on the region's live state."""
        terms, rg, offs = [], [], []
        for (kind, r, lanes, off) in sb.livein:
            for c in range(4):
                if not (lanes >> c & 1) or (kind == 1 and c > 0):
                    continue
                arr = {0: f'vu.m_vfReady[{r}][{c}]', 1: f'vu.m_viReady[{r}]', 2: f'vu.m_accReady[{c}]'}[kind]
                rg.append(f'{arr} > e + {off}u')
                offs.append(off)
        if rg:
            # every ready cycle is <= m_readyMax (= rmax here), the invariant staticEntryOk's early exit relies on
            terms.append(f'(rmax > e + {min(offs)}u && (' + ' || '.join(rg) + '))')
        if sb.fdiv != 0xFFFF:
            terms.append(f'(vu.m_fdiv.valid && vu.m_fdiv.readyCycle > e + {sb.fdiv}u)')
        if sb.efuop != 0xFFFF:
            terms.append(f'vu.m_efuResourceReady > e + {sb.efuop}u')
        if sb.efuentry != 0xFFFF:
            for k2 in range(2):
                terms.append(f'(vu.m_efu[{k2}].valid && vu.m_efu[{k2}].readyCycle > e + {sb.efuentry}u)')
        if sb.xgkick:
            terms.append('xga')
        return ' || '.join(terms) if terms else 'false'

    def emit_succ_r3(self, mkey):
        w = self.w
        succs = sorted(bb for (a, bb) in self.edges if a == mkey)
        brs = {self.blocks[x].start: x for (a, x, y) in sorted(self.bridges) if a == mkey}
        used = set()
        for sk in succs:
            sb = self.blocks[sk]
            bx = brs.get(sb.start)
            if bx is not None:
                used.add(bx)
            fb = f'goto D{bx:016x};' if bx is not None else None
            w(f'    if (npc == {sb.start * 8}u) {{')
            w(f'        if (e + {sb.last + 1}u > bud) {{ {fb or "A07F_EXIT(3); goto X;"} }}')
            if (mkey, sk) not in self.checked:
                if sb.xgkick:
                    w(f'        if (xga) {{ {fb or "A07F_EXIT(4); goto X;"} }}')
                w(f'        goto L{sk:016x};')
            else:
                w(f'        if (!({self.entry_fail(sb)})) goto L{sk:016x};')
                w(f'        {fb or "A07F_EXIT(7); goto X;"}')
            w('    }')
        for start, bx in sorted(brs.items()):
            if bx in used:
                continue
            xb = self.blocks[bx]
            w(f'    if (npc == {start * 8}u) {{')
            w(f'        if (e + {xb.last + 1}u <= bud && !({self.entry_fail(xb)})) {{ A07F_EXIT(8); goto X; }}')
            w(f'        goto D{bx:016x};')
            w('    }')
        w('    A07F_EXIT(2); goto X;')

    def emit_bridge(self, x):
        w = self.w
        y = NEXT[x]
        bx, by = self.blocks[x], self.blocks[y]
        p = bx.pairs[0]
        so, si = self.sync_out(), self.sync_in()
        w(f'D{x:016x}: // A07F-R3 bridge: F static attempt of {x:016x} refused -> dynamic pair {bx.start} (pc 0x{bx.start * 8:04x}), then {y:016x}')
        if self.xflags:
            w(f'    {self.xpush()} // A07F-R4: bridges never absorb')
        w('    A07F_COUNT(bridges, 1);')
        w('    {')
        w('        uint64_t rdy = e; // calculatePairReadyCycle')
        for U in (p.U, p.L):
            for (reg, lanes) in U.vfr:
                for c in lanes_to_comps(lanes):
                    w(f'        rdy = std::max<uint64_t>(rdy, vu.m_vfReady[{reg}][{c}]);')
            for r in range(1, 16):
                if U.vir >> r & 1:
                    w(f'        rdy = std::max<uint64_t>(rdy, vu.m_viReady[{r}]);')
            for c in lanes_to_comps(U.accr):
                w(f'        rdy = std::max<uint64_t>(rdy, vu.m_accReady[{c}]);')
        w('        if (rdy > e) {')
        w(f'            if (rdy >= bud) {{ {so} R::stall(vu, e, bud); {si} e = bud; A07F_EXIT(5); goto X; }}')
        w(f'            {so} R::stall(vu, e, rdy); {si} e = rdy;')
        w('        }')
        w('    }')

        class _B:
            pass
        db = _B()
        db.start, db.count, db.pairs, db.plain, db.off = bx.start, 1, [p], [0], [0]
        dinf = _B()
        dinf.b, dinf.dead, dinf.ebit_pair, dinf.branch_pair = db, set(), None, None
        w('    {')
        self.emit_pair(dinf, 0, p)
        w('    }')
        # markPairWrites at the pair's cycle e
        w('    {')
        if p.L.vfw[0] != 0 and p.suppress != p.L.vfw[0]:
            lat = p.L.vflat or p.L.lat
            for c in lanes_to_comps(p.L.vfw[1]):
                w(f'        vu.m_vfReady[{p.L.vfw[0]}][{c}] = e + {lat}u;')
        if p.U.vfw[0] != 0:
            lat = p.U.vflat or p.U.lat
            for c in lanes_to_comps(p.U.vfw[1]):
                w(f'        vu.m_vfReady[{p.U.vfw[0]}][{c}] = e + {lat}u;')
        if p.L.viw & 0xFFFE:
            lat = p.L.vilat or p.L.lat
            for r in range(1, 16):
                if p.L.viw >> r & 1:
                    w(f'        vu.m_viReady[{r}] = e + {lat}u;')
        for c in lanes_to_comps(p.U.accw):
            w(f'        vu.m_accReady[{c}] = e + 1u;')
        mx = max(p.L.vflat, p.L.vilat, p.L.lat, p.U.vflat, p.U.lat, 1)
        w(f'        rmax = std::max<uint64_t>(rmax, e + {mx}u);')
        w('    }')
        w(f'    vu.m_currentUpperInstruction = 0x{p.upper:08x}u;')
        w(f'    npc = {(bx.start + 1) * 8}u;')
        w('    e += 1u; // advanceOneCycle')
        w(f'    if (__builtin_expect({self.due("e")}, 0)) {{ {so} R::blockEnd(vu, e); {si} }}')
        w('    if (vu.m_stopRequested || e >= bud) { A07F_EXIT(1); goto X; }')
        # F's next loop iteration: static attempt of Y (usable && fits && staticEntryOk), else Y's first pair dynamic
        ok = f'e + {by.last + 1}u <= bud && !({self.entry_fail(by)})'
        nxt = f'goto D{y:016x};' if y in self.bxs else 'A07F_EXIT(6); goto X;'
        if y in self.members:
            w(f'    if ({ok}) goto L{y:016x};')
        else:
            w(f'    if ({ok}) {{ A07F_EXIT(8); goto X; }}')
        w(f'    {nxt}')

    def emit_pair(self, inf, k, p):
        b = inf.b
        w = self.w
        pl = b.plain[k]
        pc = (b.start + k) * 8
        off = b.off[k]
        c = f'(e + {off}u)'
        so, si = self.sync_out(), self.sync_in()
        w(f'        // pair {k} pc 0x{pc:04x} @{off}: upper 0x{p.upper:08x} lower 0x{p.lower:08x} plain {pl}')
        if k > 0:
            prev = f'(e + {b.off[k - 1]}u)'
            if NEG == 'xgstep':
                w(f'        if (__builtin_expect({c} >= nc, 0)) {{ {so} R::commit(vu, {c}); {si} }}')
            elif NEG == 'qearly':
                # premature delayed-effect commitment: deadlines (Q/P results, queued stores) committed one cycle early
                w(f'        if (__builtin_expect(xga | ({c} + 1u >= nc), 0)) {{ {so} R::step(vu, {prev}, {c}); R::commit(vu, {c} + 1u); vu.m_cycle = {c}; {si} }}')
            else:
                dc = f'{off}u >= rem' if R4_LIMIT2 else self.due(c)
                w(f'        if (__builtin_expect({dc}, 0)) {{ {so} R::step(vu, {prev}, {c}); {si} }}')
        # F's generator: how the pair is emitted (decides VI backup recording)
        nxt_branch = k + 1 < b.count and is_branch(b.pairs[k + 1].lower, b.pairs[k + 1].upper)
        if pl & 8 and k + 1 < b.count and not nxt_branch:
            ptype = 'pairNB'
        elif pl == 0 or pl & 8:
            ptype = 'pair'
        else:
            ptype = 'plain'
        runs_upper = pl == 0 or bool(pl & 2) or ptype in ('pair', 'pairNB')
        runs_lower = (pl == 0 or bool(pl & 4) or ptype in ('pair', 'pairNB')) and not p.i
        w('        {')
        # VI backup: old value of the written VI (pair<> only)
        wvi = 0
        if ptype == 'pair' and not p.i and p.lower not in (0, 0x8000033C):
            vw = p.L.viw & 0xFFFE
            if vw:
                wvi = (vw & -vw).bit_length() - 1
        if wvi:
            w(f'            const int32_t oldVi = {self.I(wvi)};')
        shadow = 0
        has_shadow = (not p.i) and classify_upper(p.upper)[0] != 'nop' and p.lower not in (0, 0x8000033C)
        if has_shadow and p.shadow and runs_upper and runs_lower:
            shadow = p.shadow
        if shadow:
            w(f'            const __m128 shv = v{shadow}, shn = n{shadow};')
        if runs_upper:
            self.emit_upper(inf, k, p, c, pc)
        if p.i:
            w(f'            vu.m_state.i = R::bitsf(0x{normalize_operand_bits(p.lower):08x}u);')
        if shadow:
            w(f'            const __m128 upv = v{shadow}, upn = n{shadow}; v{shadow} = shv; n{shadow} = shn;')
        if runs_lower:
            self.emit_lower(inf, k, p, c, pc)
        if shadow:
            w(f'            v{shadow} = upv; n{shadow} = upn;')
        # pair end: VI backup state as F leaves it
        if wvi and p.L.dbr:
            w(f'            bkv = true; bkr = {wvi}; bkval = oldVi;')
        else:
            w('            bkv = false;')
        if p.e:
            w('            vu.m_state.ebit = true;')
        if inf.ebit_pair is not None and k == b.count - 1:
            w('            ended = true;')
        if inf.branch_pair is not None and k == b.count - 1:
            w(f'            npc = tk ? (tgt & 0x3FFFu) : {inf.fallthrough}u;')
        w('        }')

    def emit_upper(self, inf, k, p, c, pc):
        w = self.w
        u = p.upper
        kind, dst = classify_upper(u)
        dest, ft, fs, fd = fld(u)
        mask = REV4[dest]
        so, si = self.sync_out(), self.sync_in()
        if kind == 'nop':
            return
        if kind == 'clip':
            w(f'            R::clip(vu, {self.V(fs)}, {self.V(ft)}, {c}, {pc}u, fh, fc);')
            return
        if kind == 'simple_mm' or kind == 'simple_cvt':
            w(f'            {{ const __m128 r = R::simple<0x{u:08x}u>(vu, {self.V(fs)}, {self.N(fs)}, {self.N(ft)});')
            if dst != 0:
                w(f'              v{dst} = R::blend<{mask}>(v{dst}, r);')
                if kind == 'simple_mm':
                    w(f'              n{dst} = R::blend<{mask}>(n{dst}, r); }}')
                else:
                    w(f'              n{dst} = R::norm(v{dst}); }}')
            else:
                w('              (void)r; }')
            return
        slow_regs = sorted(({fs, ft, fd} if (u & 0x3F) < 0x3C else {fs, ft}) - {0})
        slow = (f'{so} ' + ' '.join(self.store_vf(r) for r in slow_regs) +
                ' _mm_storeu_ps(vu.m_state.acc, acc);' +
                f' vu.m_cycle = {c}; vu.m_state.pc = {pc}u; vu.execUpperGeneric(0x{u:08x}u); {si} ' +
                ' '.join(self.load_vf(r) for r in slow_regs) +
                ' acc = _mm_loadu_ps(vu.m_state.acc); nacc = R::norm(acc);'
                ' _mm_storeu_ps(vu.m_state.vf[0], R::vf0()); vu.m_state.vi[0] = 0;')
        if kind == 'generic':
            w(f'            A07F_COUNT(slowUpper, 1); {slow}')
            return
        dead = 'true' if k in inf.dead else 'false'
        if NEG == 'flags' and k in inf.dead:
            dead = 'false'
        w('            {')
        w('                __m128 r;')
        cf = f'({c} - 1u)' if NEG == 'flagready' else c
        xa = self.xflags and self.cur is not None and self.absorb.get(self.cur) == k
        xd = self.xflags and self.cur is not None and self.defer.get(self.cur) == k
        if xa:
            # A07F-R4: absorb a deferred entry of the predecessor block (what fmac<I,true> would have put into dsk)
            w('                if (pend) { dsk |= pxs | pst; pend = false; } // A07F-R4 absorb')
        if xd:
            assert dead == 'false'
            w(f'                ppc = {pc}u; // A07F-R4 defer: entry kept in locals until absorbed or pushed')
            w(f'                if (__builtin_expect(!R::fmacDefer<0x{u:08x}u>(vu, {self.V(fs)}, {self.N(fs)}, {self.V(ft)}, {self.N(ft)}, nacc, {cf}, dsk, r, pend, pmac, pst, pxs, pcy), 0))')
        else:
            w(f'                if (__builtin_expect(!R::fmac<0x{u:08x}u, {dead}>(vu, {self.V(fs)}, {self.N(fs)}, {self.V(ft)}, {self.N(ft)}, nacc, {cf}, {pc}u, fh, fc, dsk, r), 0))')
        w(f'                {{ A07F_COUNT(slowUpper, 1); {slow} }}')
        if dest != 0:
            if dst == 'acc':
                w(f'                else {{ acc = R::blend<{mask}>(acc, r); nacc = R::blend<{mask}>(nacc, r); }}')
            elif dst != 0:
                if NEG == 'lanes':
                    w(f'                else {{ v{dst} = R::blend<15>(v{dst}, r); n{dst} = R::blend<15>(n{dst}, r); }}')
                else:
                    w(f'                else {{ v{dst} = R::blend<{mask}>(v{dst}, r); n{dst} = R::blend<{mask}>(n{dst}, r); }}')
        w('            }')

    def emit_lower(self, inf, k, p, c, pc):
        w = self.w
        l = p.lower
        lk = lower_kind(l)
        dest = (l >> 21) & 15
        mask = REV4[dest]
        vt, vs = (l >> 16) & 31, (l >> 11) & 31
        it, is_, id_ = (l >> 16) & 15, (l >> 11) & 15, (l >> 6) & 15
        so, si = self.sync_out(), self.sync_in()
        V, N, I = self.V, self.N, self.I
        addr_imm = f'static_cast<uint32_t>(static_cast<int32_t>({{}} + ({imm11(l)}))) * 16u & 0x3FFFu'

        def loadvf(addr, reg):
            w(f'            {{ const uint32_t a = {addr}; const __m128 mm = _mm_loadu_ps(reinterpret_cast<const float *>(d + a));')
            if reg != 0:
                w(f'              v{reg} = R::blend<{mask}>(v{reg}, mm); n{reg} = R::blend<{mask}>(n{reg}, R::norm(mm)); }}')
            else:
                w('              (void)mm; }')

        def storevf(addr, reg):
            w(f'            {{ const uint32_t a = {addr}; uint32_t wv[4]; const __m128 src = {V(reg)}; std::memcpy(wv, &src, 16);')
            direct = ' '.join(f'std::memcpy(d + a + {4 * cc}u, &wv[{cc}], 4);' for cc in range(4) if dest >> (3 - cc) & 1)
            if NEG == 'sqdirect':
                w(f'              {{ {direct} }} }}')
                return
            w(f'              if (__builtin_expect(!xga, 1)) {{ {direct} }}')
            w(f'              else {{ {so} vu.m_cycle = {c}; vu.queueStore(a, wv, {dest}u); {si} }} }}')

        if lk == 'nop':
            return
        if lk == 'lq':
            loadvf(addr_imm.format(I(is_)), vt)
        elif lk == 'sq':
            storevf(addr_imm.format(I(it)), vs)
        elif lk == 'ilw':
            comp = 0 if dest & 8 else 1 if dest & 4 else 2 if dest & 2 else 3
            w(f'            {{ const uint32_t a = {addr_imm.format(I(is_))}; uint32_t v; std::memcpy(&v, d + a + {comp * 4}u, 4);')
            w(f'              {"i%d = static_cast<int32_t>(static_cast<int16_t>(v & 0xFFFFu));" % it if it else "(void)v;"} }}')
        elif lk == 'isw':
            w(f'            {{ const uint32_t a = {addr_imm.format(I(is_))}; const uint32_t val = static_cast<uint32_t>(static_cast<uint16_t>({I(it)} & 0xFFFF));')
            if NEG == 'isw':
                direct = ' '.join(f'std::memcpy(d + a + {4 * cc}u, &val, 4);' for cc in range(4) if dest >> (3 - cc) & 1)
                w(f'              {direct} }}')
            else:
                w(f'              const uint32_t words[4] = {{val, val, val, val}}; {so} vu.m_cycle = {c}; vu.queueStore(a, words, {dest}u); {si} }}')
        elif lk in ('iaddiu', 'isubiu'):
            imm = (l & 0x7FF) | ((l >> 10) & 0x7800)
            imm = imm - 0x10000 if imm & 0x8000 else imm
            if it:
                opx = '+' if lk == 'iaddiu' else '-'
                w(f'            i{it} = static_cast<int16_t>({I(is_)} {opx} ({imm}));')
        elif lk in ('iadd', 'isub', 'iand', 'ior'):
            if id_:
                if lk == 'iadd':
                    w(f'            i{id_} = static_cast<int16_t>({I(is_)} + {I(it)});')
                elif lk == 'isub':
                    w(f'            i{id_} = static_cast<int16_t>({I(is_)} - {I(it)});')
                elif lk == 'iand':
                    w(f'            i{id_} = {I(is_)} & {I(it)};')
                else:
                    w(f'            i{id_} = {I(is_)} | {I(it)};')
        elif lk == 'iaddi':
            imm5 = (l >> 6) & 0x1F
            imm5 = imm5 - 32 if imm5 & 0x10 else imm5
            if it:
                w(f'            i{it} = static_cast<int16_t>({I(is_)} + ({imm5}));')
        elif lk == 'move':
            if vt:
                w(f'            {{ const __m128 sv = {V(vs)}, sn = {N(vs)}; v{vt} = R::blend<{mask}>(v{vt}, sv); n{vt} = R::blend<{mask}>(n{vt}, sn); }}')
        elif lk == 'mr32':
            if vt:
                w(f'            {{ const __m128 sv = {V(vs)}, sn = {N(vs)}; v{vt} = R::blend<{mask}>(v{vt}, _mm_shuffle_ps(sv, sv, _MM_SHUFFLE(0, 3, 2, 1))); n{vt} = R::blend<{mask}>(n{vt}, _mm_shuffle_ps(sn, sn, _MM_SHUFFLE(0, 3, 2, 1))); }}')
        elif lk == 'lqi':
            loadvf(f'static_cast<uint32_t>(static_cast<uint16_t>({I(is_)})) * 16u & 0x3FFFu', vt)
            if is_:
                w(f'            i{is_} = static_cast<int16_t>(i{is_} + 1);')
        elif lk == 'sqi':
            storevf(f'static_cast<uint32_t>(static_cast<uint16_t>({I(it)})) * 16u & 0x3FFFu', vs)
            if it:
                w(f'            i{it} = static_cast<int16_t>(i{it} + 1);')
        elif lk == 'mtir':
            comp = (l >> 21) & 3
            if it:
                w(f'            i{it} = static_cast<int32_t>(static_cast<int16_t>(static_cast<uint32_t>(_mm_extract_ps({V(vs)}, {comp})) & 0xFFFFu));')
        elif lk == 'mfir':
            if vt:
                w(f'            {{ const __m128 mv = _mm_castsi128_ps(_mm_set1_epi32(static_cast<int32_t>(static_cast<int16_t>({I(is_)} & 0xFFFF))));')
                w(f'              v{vt} = R::blend<{mask}>(v{vt}, mv); n{vt} = R::blend<{mask}>(n{vt}, R::norm(mv)); }}')
        elif lk == 'branch':
            oph = (l >> 25) & 0x7F

            def bvi(r):
                return '0' if r == 0 else f'static_cast<int16_t>((bkv && bkr == {r}) ? bkval : i{r})'
            if oph in (0x24, 0x25):
                w(f'            tgt = (static_cast<uint32_t>(static_cast<uint16_t>({bvi(is_)})) * 8u) & 0x3FFFu; tk = true;')
            else:
                tg = (pc + 8 + imm11(l) * 8) & 0x3FFF
                cond = {0x20: 'true', 0x21: 'true', 0x28: f'{bvi(is_)} == {bvi(it)}', 0x29: f'{bvi(is_)} != {bvi(it)}',
                        0x2C: f'{bvi(is_)} < 0', 0x2D: f'{bvi(is_)} > 0', 0x2E: f'{bvi(is_)} <= 0', 0x2F: f'{bvi(is_)} >= 0'}[oph]
                w(f'            tgt = {tg}u; tk = {cond};')
            if oph in (0x21, 0x25) and it:
                w(f'            i{it} = {(pc + 16) // 8};')
        elif R3_NATDIV and ((l >> 25) & 0x7F) == 0x40 and (l & 0x3F) >= 0x3C and ((l & 3) | ((l >> 4) & 0x7C)) == 0x3B:
            w('            /* WAITQ: execLower does nothing (the schedule already waited) */')
        elif R3_NATDIV and ((l >> 25) & 0x7F) == 0x40 and (l & 0x3F) >= 0x3C and ((l & 3) | ((l >> 4) & 0x7C)) == 0x38:
            # A07F-R3 native DIV: execLower case 0x38 + queueQ, on the region's normalised operand locals
            fsf, ftf = (l >> 21) & 3, (l >> 23) & 3
            w(f'            {{ const float num = _mm_cvtss_f32(R::splat<{fsf}>({N(vs)})), den = _mm_cvtss_f32(R::splat<{ftf}>({N(vt)}));')
            w('              uint32_t sdi = 0u; float res;')
            w('              if (den == 0.0f) { sdi = num == 0.0f ? 0x10u : 0x20u; res = std::signbit(num) != std::signbit(den) ? -std::numeric_limits<float>::max() : std::numeric_limits<float>::max(); }')
            w('              else res = num / den;')
            w('              uint32_t ig = 0u; res = vu.normalizeResult(res, ig); res = vu.normalizeResult(res, ig);')
            w(f'              vu.m_fdiv.valid = true; vu.m_fdiv.readyCycle = {c} + 7u; if ({c} + 7u < vu.m_nextCommit) vu.m_nextCommit = {c} + 7u;')
            w('              nc = vu.m_nextCommit; vu.m_fdiv.value = res; vu.m_fdiv.statusDi = sdi & 0x30u;' +
              (' lim = xga ? 0u : nc;' + REM + ' }' if R4_LIMIT else ' }'))
        else:
            # anything else: F's interpreter, with exactly the registers it uses in VU state
            regs = sorted({r for r, _ in p.L.vfr} | {p.L.vfw[0]} - {0})
            vis = sorted({r for r in range(1, 16) if (p.L.vir | p.L.viw) >> r & 1} | ({it, is_, id_} - {0}))
            pre = ' '.join(self.store_vf(r) for r in regs) + ' ' + ' '.join(f'vu.m_state.vi[{r}] = i{r};' for r in vis)
            post = ' '.join(self.load_vf(r) for r in regs) + ' ' + ' '.join(f'i{r} = vu.m_state.vi[{r}];' for r in vis)
            w(f'            A07F_COUNT(slowLower, 1); {so} {pre} vu.m_state.pc = {pc}u; vu.m_cycle = {c};')
            w('            vu.m_viBranchBackupValid = bkv; if (bkv) { vu.m_viBranchBackupReg = bkr; vu.m_viBranchBackupValue = bkval; }')
            w(f'            vu.execLower(0x{l:08x}u, d, ds, gs, m, 0x{p.upper:08x}u); {si} {post}')
            w('            _mm_storeu_ps(vu.m_state.vf[0], R::vf0()); vu.m_state.vi[0] = 0;')


# ---------------------------------------------------------------- driver
PRELUDE = r'''
#include "runtime/ps2_vu1_region.h"
#include <cstdio>
#include <cstdlib>

namespace
{
using R = VU1RegionOps;
#ifdef A07F_REGION_STATS
struct A07fRegionStats
{
    uint64_t entries = 0, guardFail = 0, blocksIn = 0, pairsIn = 0, slowUpper = 0, slowLower = 0, exits[5]{};
    ~A07fRegionStats()
    {
        std::fprintf(stderr, "[a07f-region] entries=%llu guard_fail=%llu blocks=%llu pairs=%llu slow_upper=%llu slow_lower=%llu "
                     "exit_terminal=%llu exit_stop_or_budget=%llu exit_successor=%llu exit_block_fit=%llu exit_xgkick=%llu\n",
                     (unsigned long long)entries, (unsigned long long)guardFail, (unsigned long long)blocksIn,
                     (unsigned long long)pairsIn, (unsigned long long)slowUpper, (unsigned long long)slowLower,
                     (unsigned long long)exits[0], (unsigned long long)exits[1], (unsigned long long)exits[2],
                     (unsigned long long)exits[3], (unsigned long long)exits[4]);
    }
} g_a07fStats;
#define A07F_COUNT(f, n) (g_a07fStats.f += (n))
#define A07F_EXIT(r) (++g_a07fStats.exits[r])
#else
#define A07F_COUNT(f, n) ((void)0)
#define A07F_EXIT(r) ((void)0)
#endif
}
'''


PRELUDE_R3 = PRELUDE.replace('slowLower = 0, exits[5]{};', 'slowLower = 0, bridges = 0, exits[9]{};').replace(
    '"exit_terminal=%llu exit_stop_or_budget=%llu exit_successor=%llu exit_block_fit=%llu exit_xgkick=%llu\\n",',
    '"exit_terminal=%llu exit_stop_or_budget=%llu exit_successor=%llu exit_block_fit=%llu exit_xgkick=%llu "\n'
    '                     "bridges=%llu exit_bridge_budget=%llu exit_after_bridge=%llu exit_checked=%llu exit_static_x=%llu\\n",').replace(
    '(unsigned long long)exits[3], (unsigned long long)exits[4]);',
    '(unsigned long long)exits[3], (unsigned long long)exits[4], (unsigned long long)bridges, (unsigned long long)exits[5],\n'
    '                     (unsigned long long)exits[6], (unsigned long long)exits[7], (unsigned long long)exits[8]);')
assert PRELUDE_R3.count('bridges') == 3
PRELUDE_R3 = PRELUDE_R3.replace('#include <cstdio>\n', '#include <cmath>\n#include <cstdio>\n#include <limits>\n', 1)


def main():
    vbls = sys.argv[1:]
    if not vbls:
        raise SystemExit(__doc__)
    blocks_vbl = g12.read_logs(vbls)
    dump = os.environ.get('A07F_DUMP')
    if not dump:
        assert len(vbls) == 1, 'analyzer dump needs one VBL'
        dump = str(ROOT / 'a07f.dump')
        ROOT.mkdir(parents=True, exist_ok=True)
        if not ANALYZE:
            raise SystemExit('set A07F_DUMP=<dump> or A07F_ANALYZE=<vu1analyze executable>')
        subprocess.run([str(ANALYZE), 'dump', vbls[0], dump], check=True, stdout=subprocess.DEVNULL)
    blocks = parse(dump)
    assert set(blocks) == set(blocks_vbl), 'dump and VBL disagree'
    for k, (start, pairs) in blocks_vbl.items():
        b = blocks[k]
        assert b.start == start and [(p.lower, p.upper) for p in b.pairs] == [(lo, up) for lo, up, _ in pairs]
        assert b.plain == [pl for _, _, pl in pairs], hex(k)
    if R3_FLAGS:
        for k, (start, pairs) in blocks_vbl.items():
            key = tuple(pairs)
            val = (list(blocks[k].off), blocks[k].last + 1)
            FLAG_SCHED[key] = val if FLAG_SCHED.get(key, val) == val else None
        g12.dead_flag_pairs = r3_dead_flag_pairs
    infos = {k: BlockInfo(b) for k, b in blocks.items()}
    succ = [x for x in os.environ.get('A07F_SUCC', '').split(':') if x]
    regions = select_regions(blocks, infos, succ)
    report = [f'# {GEN_VERSION} mode={MODE} neg={NEG or "-"} vbl={",".join(vbls)} succ={len(succ)} files']
    for k, inf in sorted(infos.items()):
        if inf.reject:
            report.append(f'reject-block {k:016x} {inf.reject}')
    keys = sorted(blocks_vbl)
    # The first banner line keeps its historical text so regenerated TUs stay byte-identical to the qualified
    # A07F-R4 translation units (this file was developed as runs/a07f/tools/regiongen.py).
    out = ['// Generated by runs/a07f/tools/regiongen.py (A07F experiment) from VU1 microcode the game ran.',
           '// Derived from game code: never commit or distribute this file.',
           f'// {GEN_VERSION} mode={MODE}' + (f' NEGATIVE={NEG}' if NEG else '')]
    if os.environ.get('A07F_OBSERVE') == '1':
        out.append('#define A07F_REGION_OBSERVE 1 // test-only observation build (RG-OBS)')
    if os.environ.get('A07F_STATS') == '1':
        out.append('#define A07F_REGION_STATS 1 // counters build (never timed)')
    out += ['#include "runtime/ps2_vu1_fastops.h"', '', 'namespace', '{', 'using F = VU1FastOps;', '']
    for key in keys:
        start, pairs = blocks_vbl[key]
        out.append(g12.emit_block(key, start, pairs))
    out.append('}')
    out.append(PRELUDE_R3 if R3 else PRELUDE)
    if SITE_STATS:
        out.append('namespace { extern uint64_t g_a07fSites[]; }')
        out.append('#define A07F_SITE(n) (++g_a07fSites[n])')
    out.append('namespace')
    out.append('{')
    heads = {}
    rid = 0
    for head, members, edges in regions:
        if head in heads:
            continue
        if R3:
            brs = {(a, x, y) for (a, x, y) in BRIDGES if a in members and y in members}
            if head in REGION_BRIDGES:
                brs |= set(REGION_BRIDGES[head])
            edges2, checked2, brs2, instate, minarr, rejected, dl = dataflow_r3(blocks, infos, head, members, set(edges), brs)
        else:
            edges2, instate, minarr, rejected = dataflow(blocks, infos, head, members, set(edges))
            checked2, brs2, dl = set(), set(), []
        members2 = [mm for mm in members if mm in minarr]
        for a, bb, why in rejected:
            report.append(f'reject-edge r{rid} {a:016x}->{bb:016x} {why}')
        if len(members2) < 2 and not any(a == bb for a, bb in edges2 | checked2) and not brs2 and MODE != 'RL':
            report.append(f'drop-region head {head:016x} (no internal edge left)')
            continue
        em = Emitter(blocks, infos, rid, head, members2, edges2, instate, minarr, checked2, brs2, dl)
        out.append(em.emit())
        heads[head] = rid
        report.append(f'region r{rid} head {head:016x} blocks {len(members2)} pairs {sum(blocks[x].count for x in members2)} '
                      f'edges {len(edges2)} guards {em.nguards} vf {len(em.vfregs)} vi {len(em.viregs)}'
                      + (f' checked {len(checked2)} bridges {len(brs2)}' if R3 else ''))
        for mm in members2:
            report.append(f'  member {mm:016x} start {blocks[mm].start} count {blocks[mm].count} minarr {minarr[mm]}')
        for a, bb in sorted(edges2):
            report.append(f'  edge {a:016x} -> {bb:016x}')
        for a, bb in sorted(checked2):
            report.append(f'  checked-edge {a:016x} -> {bb:016x}')
        for a, x, y in sorted(brs2):
            report.append(f'  bridge {a:016x} => D({x:016x}, pair {blocks[x].start}) => {y:016x}')
        rid += 1
    if SITE_STATS:
        out.append(f'uint64_t g_a07fSites[{max(len(SITES), 1)}];')
        out.append('const char *const kA07fSiteNames[] = {')
        for (rid_, lab, why) in SITES:
            out.append(f'    "r{rid_} {lab} exit{why}",')
        out.append('};')
        out.append('struct A07fSitePrinter { ~A07fSitePrinter() { for (size_t i = 0; i < sizeof(kA07fSiteNames) / sizeof(kA07fSiteNames[0]); ++i)'
                   ' if (g_a07fSites[i]) std::fprintf(stderr, "[a07f-site] %s %llu\\n", kA07fSiteNames[i], (unsigned long long)g_a07fSites[i]); } } g_a07fSitePrinter;')
    out.append('const VU1Interpreter::CompiledBlockEntry kBlocksF[] = {')
    for key in keys:
        out.append(f'    {{0x{key:016x}ull, b_{key:016x}}},')
    out.append('};')
    out.append('const VU1Interpreter::CompiledBlockEntry kBlocksRegion[] = {')
    for key in keys:
        fn = f'r_{key:016x}' if key in heads else f'b_{key:016x}'
        out.append(f'    {{0x{key:016x}ull, {fn}}},')
    out.append('};')
    out += ['', 'struct Register', '{', '    Register()', '    {',
            '        const char *env = std::getenv("PS2X_VU1_REGIONS");',
            '        const bool regions = env && env[0] == \'1\';',
            '        VU1Interpreter::registerCompatibleBlocks(regions ? kBlocksRegion : kBlocksF, sizeof(kBlocksF) / sizeof(kBlocksF[0]));',
            '    }', '} g_register;', '}', '']
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text('\n'.join(out))
    rep = os.environ.get('A07F_REPORT')
    if rep:
        Path(rep).write_text('\n'.join(report) + '\n')
    print(f'{len(keys)} blocks, {sum(len(blocks_vbl[k][1]) for k in keys)} pairs, {len(heads)} regions -> {OUT}')
    if 'rs-items' in XSTATS:
        print(f'r4-rstore: {XSTATS["rs-skipped"]} of {XSTATS["rs-items"]} readiness stores skipped on proven-edge paths')
    if 'supp-heads' in XSTATS:
        print(f'r4-supp-heads: {XSTATS["supp-heads"]} new regions')
    if R4_XFLAGS:
        print(f'r4-xflags: regions {XSTATS["regions"]} deferring blocks {XSTATS["defer"]} absorbing edges {XSTATS["absorb"]} '
              f'transparent carriers {XSTATS.get("transparent-carriers", 0)}')
        print('r4-xflags reasons: ' + ' '.join(f'{k}={v}' for k, v in sorted(XSTATS.items()) if ':' in k))


if __name__ == '__main__':
    main()
