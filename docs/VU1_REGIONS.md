# Register-local VU1 regions

Native VU1 blocks (see [VU1_PERFORMANCE.md](VU1_PERFORMANCE.md)) run one static block per call from the
scheduler loop. A *region* runs several such blocks inside one native function. VF, VI and ACC stay in C++
locals across pairs and internal block boundaries. Every other piece of state (flag ring, Q/P/I/R, FDIV/EFU,
stores, XGKICK, readiness tables) stays in the interpreter and changes at the same cycles, in the same order,
as with the plain blocks and the scheduler loop.

Regions are **experimental and opt-in**. They need a generated region translation unit (built locally, never
distributed) and `PS2X_VU1_REGIONS=1` at process start. Without the variable, the region TU registers its plain
block table. The standard Windows launcher's **Optimize** option generates plain blocks with
`tools/vu1gen.py`. Interpreter fallback remains available with either block table. The older scheduled-program
experiment (`PS2X_VU1_PROGRAMS`, `xenosaga_vu1_programs.cpp`) is a separate mechanism and remains offline-only.

## Runtime switches

| Variable | Effect |
|---|---|
| `PS2X_VU1_NATIVE=1` | allow registered native blocks (`0` = interpreter control) |
| `PS2X_VU1_REGIONS=1` | with a region TU: register the region table; unset/`0`: the plain block table |
| `PS2X_PROFILE=1` | per-event host-time accounting (heartbeat shares); unset/`0`: no clock reads, counters stay 0 |

## What a region does at its boundaries

* **Entry.** A region is registered under its head block's key and reached through the normal static-block
  dispatch. On entry it checks the member instruction words. The result is cached per process-unique
  decoded-code identity (`m_codeIdentity`, from a global counter, never reused), never per interpreter
  address. It also checks the readiness of externally sourced live-ins, the FDIV state, idle write pipelines,
  and the VU data pointer and size.
* **Internal edges.** An edge is either *proven* (the successor's static entry follows from the runtime's own
  schedules) or *checked* at run time with the scheduler's own `staticEntryOk` condition. At each boundary the
  region applies the budget, the stop request and the XGKICK test exactly as the scheduler loop would.
  `noteRegionBlocks` applies the per-block accounting.
* **Dynamic-pair bridges.** Where the scheduler would run one dynamic pair (a one-cycle stall) and then resume
  static execution, the region performs that step natively: the stall, the pair, `markPairWrites` and
  `advanceOneCycle`. It chains up to 8 such steps.
* **Exits.** Anything else leaves at the block boundary with the post-block state the loop expects. The loop
  then continues, including the interpreter fallback.

## Generating a region TU (developer workflow)

All inputs and outputs are private: they contain or are derived from game code. Keep them outside the
repository (`.gitignore` covers `*.dump`, `succ-*.txt`, `*.vbl` and the generated TU).

1. Collect VBL1 block logs and independent XVU1 captures as described in VU1_PERFORMANCE.md.
2. Build `vu1_replay` from the patched runtime (`-DPS2X_BUILD_VU_REPLAY=ON`), then the schedule analyzer
   against that build:
   `python3 port/tools/vu1analyze_build.py <build-dir>` → `<build-dir>/a07/vu1analyze`.
3. Schedule dump: `vu1analyze dump <blocks.vbl> <blocks.dump>`.
   Successor traces, one per formation capture: `vu1analyze succ <capture.bin> <succ-NAME.txt> 2`.
4. Generate:

```sh
A07F_DUMP=blocks.dump A07F_SUCC=succ-a.txt:succ-b.txt:... \
A07FR2_GUARD_RMAX=1 A07FR2_REENTRY=1 A07FR3_BRIDGE=1 A07FR3_FLAGS=1 A07FR3_NATDIV=1 \
A07FR3_SUCC_SUPP=succ-x.txt:... A07FR3_SUPP_EXTEND=1 A07FR3_EXTEND_DOMINANT=1 \
A07FR4_SUPP_HEADS=2 A07FR4_XFLAGS=1 A07FR4_LIMIT=2 A07FR4_RSTORE=1 \
XS_ROOT=<work> python3 port/tools/vu1regiongen.py blocks.vbl
```

This is the option set of the qualified build W-R4-XSLR3. `A07F_SUCC` lists the primary formation traces and
`A07FR3_SUCC_SUPP` the supplementary ones. `A07F_REPORT=<file>` writes the region report (members, edges,
guards, rejected edges). Every option is off by default. With no option the generator emits the plain block
generator's output plus trace-formed regions. `A07F_OBSERVE=1` and `A07F_STATS=1` build test-only
observation and counter twins; never time or ship them. `A07F_NEG` injects isolated faults for negative
controls.

5. Copy `<work>/recomp/xenosaga_vu1_blocks.cpp` into the PS2Recomp runner directory and rebuild.

| Option | Mechanism |
|---|---|
| `A07FR2_GUARD_RMAX` | one `m_readyMax` pre-check replaces up to 57 per-entry readiness guards |
| `A07FR2_REENTRY` | extra region heads at members the traces show entered from outside |
| `A07FR3_BRIDGE` | dynamic-pair bridges, plus run-time checked internal edges |
| `A07FR3_FLAGS` | schedule-aware in-block dead-flag rule (canonical contract, §2) |
| `A07FR3_NATDIV` | DIV and WAITQ run natively inside regions |
| `A07FR3_SUCC_SUPP`, `A07FR3_SUPP_EXTEND`, `A07FR3_EXTEND_DOMINANT` | supplementary formation and dominant-path extension |
| `A07FR4_SUPP_HEADS=2` | supplementary heads at blocks entered after region exits, each with region-private bridges |
| `A07FR4_XFLAGS` | cross-block deferred flag materialisation (canonical contract, §3) |
| `A07FR4_LIMIT=2` | per-pair scheduler test fused into one precomputed limit (`off >= rem`) |
| `A07FR4_RSTORE` | readiness stores skipped on proven edges whose successor overwrites them |

## Flag equivalence contracts

Native code may hold fewer flag-pipeline entries than the interpreter. Each contract below states what must
still be identical.

### 1. Strict raw-state contract (diagnostic)

The raw flag ring is compared entry by entry at every observation point, together with every other field:
architectural registers, VU memory, ordered GIF packets, Q/P, FDIV/EFU, pending writes and their deadlines,
readiness tables, guest cycles and dispatch counts. The plain block generator (`vu1gen.py`) meets this
contract. It keeps every issued FMAC entry, because a budget-bounded return exposes the pending ring.

### 2. Canonical contract

At an observation point with cycle `now`, `view(t)` is (MAC, STATUS, CLIP) after committing every entry ready
by `t`. The canonical flag state is `view(now)`, the dead-sticky bits, and the step function of `view(t)` over
the pending ready times. Two states with the same canonical flag state give identical results for every later
flag read, FSSET, program end and continuation.

The canonical contract is the strict contract with each flag observation replaced by its canonical form.
**Everything else is still compared exactly.** It is not strict raw-state equivalence.

Under `A07FR3_FLAGS`, an FMAC entry E1 is not materialised when all of these hold:
* a later status-writing FMAC E2 is in the same static block;
* E2's entry commits inside the block (`off[E2] + 4 <= length`);
* no FSSET lies between E1 and E2;
* no flag read issues inside `[ready(E1), ready(E2))`.

E1's Z/S sticky bits are then carried into E2.

### 3. Cross-block extension (`A07FR4_XFLAGS`)

Inside a region the flag state is the ring plus at most one deferred entry held in locals. The deferred entry
is always the youngest. A block's last live FMAC entry is deferred only along proven internal paths to a block
that absorbs it. An absorbing block's first ring push is a status-writing FMAC whose window lies inside the
block, with no flag read or FSSET in that window. Blocks without ring pushes pass the entry through unchanged.

The entry is written into the ring before any of these:
* any interpreter call (every flag read, FSSET, FCSET, queued store or XGKICK goes through one);
* any bridge;
* any non-absorbing block;
* any region exit (terminal, budget/stop, successor, checked edge).

Every call return, budget-bounded return and continuation therefore sees the representation of §2.

If the ring is full, the entry is written exactly as an FMAC would write it: committed entries ready by the
issue cycle are retired first. A ring that is *still* full after that (more than 32 entries younger than four
cycles, which the schedule makes impossible) is an error stop in both representations. That case is not
claimed equivalent. Observation builds peek at ring + deferred entry at every block boundary. When the ring is
full they materialise the entry, as the native path does.

### Contract per execution mode

| Mode | Contract |
|---|---|
| Interpreter (`PS2X_VU1_NATIVE=0`) | reference behaviour |
| Plain native blocks from `vu1gen.py` | strict raw-state |
| Region TU, regions on (W-R4-XSLR3 option set) | canonical + cross-block extension |
| Region TU, regions off (`PS2X_VU1_REGIONS` unset) | canonical (plain blocks carry the §2 rule when generated with `A07FR3_FLAGS`) |
| Region TU without `A07FR3_FLAGS`/`A07FR4_XFLAGS` (e.g. W-R4-B2S) | strict raw-state |

All modes preserve architectural state and memory effects, arithmetic results, MAC/STATUS/sticky values,
pending writes and their visibility deadlines, Q/P timing, guest cycle accounting, ordered GIF output and its
timing, branch and delay-slot behaviour, program exits and continuation, and budget-bounded execution. The
canonical modes preserve the flag state in canonical form, as defined above.

These contracts are proofs about this emulator's model, checked by finite regression sets. They are not
statements about PS2 hardware.

## Qualification of record

The qualification was done on Linux replay of captured VU1 calls, with a reference build of the plain-block
runtime with every issued flag entry retained. Each comparison runs five golden runs: reference native and
interpreter, candidate native and interpreter, and the observation twin. The gates are:

* G1: reference self-consistency.
* G2: candidate native vs interpreter.
* G3: candidate interpreter exact.
* G4: candidate native exact.
* G5: observation twin, every field including per-block traces.

| Set | Comparisons |
|---|---|
| 50 captures × slices 0/7/37 | 150 |
| 8 perturbation captures × 9 slices | 72 |
| 37 synthetic sets (incl. 14 flag fixtures and 12 cross-block fixtures) × 3 slices | 111 |
| code-lifetime trials (3 captures × 24) | 72 |

Terminal vectors (terminal, stopped and budget-bounded calls) must agree. Bounded comparisons are reported as
bounded, never counted as terminal passes.

W-R4-XSLR3 passed 333/333 comparisons and 72/72 canonical lifetime trials. The integrated source reproduces
the W-R4-XSLR3 source tree exactly, and the suite was run again on the integrated build (results in the pull
request). The test inputs (captures, synthetic fixtures built on captured state, traces) are private and are
not part of this repository.

## Performance evidence

### Linux VU1 replay timing

With GS processing off, one pinned CPU and 50 captures, W-R4-XSLR3 uses 0.925× the VU1 time of the previous
region build by geometric mean and 0.907× by total time. The S2 cutscene image needs 0.71× and was used in
supplementary region formation. Replay excludes GS, IOP and EE work.

### Windows recorded route frame rates

On an i9-13900K and RTX 4090 with Vulkan paraLLEl-GS, 1024×896, X16, eight GS workers and audio on, the S2
Woglinde cutscene window (guest cycles 12.0–14.2 G) ran at 28.5–28.8 FPS vs 27.0–27.3 FPS for the previous
region build. These rates were interpolated from 5 s heartbeats. The S1 gameplay window stayed at the 30 FPS
cap in both builds. Each route had two runs per build. Sustained 30 FPS across the game remains unverified.
