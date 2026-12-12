# C6 fast VU1 core

dombom645 contributed the decoded fast VU1 engine and x64 JIT. The engine decodes instruction pairs and caches decoded blocks, then emits x64 for supported operations and uses helpers or decoded execution for other operations. The EFU polynomial approximations follow the pinned PS2Recomp VU1 interpreter. Selection depends on guest state, host ISA and OS support, visibility boundaries, and code identity. Win64 publication uses a writable-to-executable transition, instruction-cache synchronization, and unwind registration. The Linux SysV JIT was qualified through an explicit experimental build configuration.

The port's integration work fixed flag and delay ordering, XGKICK stalls and stop boundaries, replay invalidation, and ownership between runtime instances. A stable memory identity plus generation tracks changes to the microstore. The C5 path made PATH1 transfer progress visible at bounded re-entry and retained pending transfer state across a stop. C6 added checked FMAC edge handling, guarded inline arithmetic and a compact pending-flag ring while preserving guest issue and commit timing. The engine is opt-in through `PS2X_VU_FAST=1`. JIT, decoded, legacy block, offline region, and interpreter cases require distinct execution checks.

The [runtime patch](01-c6-runtime.patch) holds the seven runtime and build changes. The [replay patch](02-c6-replay-controls.patch) supplies dispatch assertions and reporting in the port's replay tool. These source changes implement VU1 execution and replay controls in the pinned Xenosaga runtime context. Game-specific generated block and region tables, exact replay inputs and route material are held privately.

## Reconstructing the source

Use a disposable clean PS2Recomp checkout at the revision in [provenance](../PROVENANCE.md). Set `PORT_PATCH` to a copy of `patches/ps2recomp-runtime.patch` from the exact pinned Xenosaga Recompiled commit and `C6_RESEARCH` to this research subdirectory. Run from the PS2Recomp root with a fresh index.

```sh
git apply --index "$PORT_PATCH"
git write-tree
git apply --index "$C6_RESEARCH/01-c6-runtime.patch"
git apply --index "$C6_RESEARCH/02-c6-replay-controls.patch"
git write-tree
```

The first tree is `dce4a53f25d7fd075edb1f03704bbf0f9ef1c30d` and the last is `c0b5878bfc131e31e4efdaa1a06d7d13d2c9d46d`. The runtime patch alone yields `461f5362605e6657974e59d8840e34b6ca199dd4`. These deltas target B0 source files inside PS2Recomp.

To reproduce the recorded execution matrix, use an x86-64 AVX2/SSE4.2 host, the pinned toolchain and build configuration, and independently obtained replay inputs. The Linux frozen timing build used GCC 14.2, CMake 3.31.6 and Ninja 1.12.1, Release without IPO, and the `PS2X_VU_JIT_SYSV_EXPERIMENT` build definition. Windows evidence used the separate native x64 artifacts built for that platform. Legacy native block and region runs also need locally reconstructed matching registrations. Use fresh processes for environment-controlled mode selection and require actual dispatch coverage with `VU_REPLAY_REQUIRE`. Source reconstruction alone cannot reproduce the sealed runtime samples.

## Qualification

- Historical Linux replay covered 38 files and 11,100 calls in each of five modes. No unexplained architectural-state, guest-cycle or ordered GIF differences were recorded. The fresh interpreter-origin Linux corpus covered 24 files, 7,200 calls per mode, 120 direct comparisons and 48 independent B0 checksum/GIF comparisons.
- Directed and seeded tests exercised state restoration, ownership and cache invalidation, flag timing and arithmetic, bounded PATH1 progress, stop/restart, and interpreter fallback after injected executable publication failures. Missing registration, decoded-only JIT coverage and invalid mode settings produced expected rejection. Focused ASan/UBSan passed. TSan did not yield a usable runtime receipt. Seven existing GS host failures were retained in the record.
- A later native Windows fresh-corpus return verified 222 child receipts, with 216 successful runs and six expected rejections. An earlier rare-program corpus passed C6 decoded and JIT comparisons, while eight files exercised zero legacy native blocks and failed that coverage gate.
- Matched Linux subsystem replay measured median warm/cold times of **1.6909 / 2.9596 µs per call**, compared with **1.8076 / 2.4323** for reconstructed regions. Paired throughput was **1.0766× warm** and **0.8277× cold**. The combined Linux warm result fell short of the 1.10× primary target.
- Native Win64 subsystem replay measured **1.7147 / 5.3459 µs per call** for C6 and **1.9012 / 2.6832** for regions, with **1.1094× warm** and **0.5002× cold** paired throughput. These are headless VU1 timings. The gameplay evidence leaves controlled end-to-end performance and broad compatibility open.
