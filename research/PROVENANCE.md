# Source provenance

The protected Xenosaga Recompiled baseline is `33e61532599158ff1288268def922fbe8ccde76a`. It has tree `4c9ed5b4a0cc7425daf8253a9dd160be11cd0be1`. Apply its `patches/ps2recomp-runtime.patch` to PS2Recomp `e5636981a1c9de368f6b71e819c3dc188dfedbf4` to obtain B0. The B0 patch SHA-256 is `485ddf7bf150236d34cc2c45b798a7484549208f1f7cc06f0b1519929515bb2a`.

| Stage | Git tree | Lineage |
| --- | --- | --- |
| B0 | `dce4a53f25d7fd075edb1f03704bbf0f9ef1c30d` | Public production runtime with legacy blocks and offline regions |
| Original fast core | `5b726e9027faae6b90e4789f9c9b3cb986e5cb7f` | dombom645's four-file addition on B0 |
| C1 | `72e4b639ef0632393b505e5d13783169c824fd85` | First integration, pipeline and generated-execution corrections |
| C2 | `0d4e4ee79104c65f54662abd997e203fc2d9831f` | Replay restore invalidation |
| C3 | `a4f0a062a0f94bc8752981638c253b46d94cc844` | Constructor invalidation |
| C4 | `d07b0f9330482659001ca3a11a726d165034651a` | Runtime ownership, code publication and instrumentation |
| C5 | `59faf8ba1053935908ccccd1a44e908639843881` | Progressive PATH1, bounded visibility, safe JIT and stopped-transfer resume |
| C6 | `c0b5878bfc131e31e4efdaa1a06d7d13d2c9d46d` | FMAC corrections, guarded inline arithmetic and compact pending flags |
| D0 | `d58aeef367cd61455cf9b7bbfd5cb99773ce73a1` | dombom645's original whole-call implementation on C6 |
| D1 | `86fd30022c2de589790c83c4661a45dfcc0044e0` | Corrective admission, timing and fallback |
| D2 | `a9ef87c3d7affec11bb2eb6439c0d4e6e039b0f4` | Full-image recognition, structured timing keys, checked dual-kick and morph corrections |

The historical consolidated C6 and D2 patch SHA-256 values are `e730a76160bfcf7869a0af1ba7b2e78e9c22647ab62d5f854c41d093df689f13` and `a6c973c489083cc4e25107a6961583e37d2762b80cf64910c1a5ef4abe76f31a`. The two C6 patches export the changes from B0 through the C6 integration in November and December 2026. Together they yield the exact C6 Git tree. The original contribution added the decoded fast core and x64 JIT. C1 through C6 added the port integration and corrections listed above.

The full D2 implementation is described in the [whole-call notes](a08d-whole-call/README.md). Two source artifacts accompany it. The [image digest helper](a08d-whole-call/image-digest/README.md) is an exact excerpt of the December 2026 D1-to-D2 integration. The [GS pressure fixture](a08d-whole-call/gs-pressure/README.md) is an unchanged, independently authored test from the December 2026 qualification. Each has its own dependencies and scope.

The [launcher patch](recomplauncher/rl02d-launcher-source.patch) is a filtered overlay of November 2026 launcher changes from the public port baseline. The historical RL02C-to-RL02D diff SHA-256 is `4a61b9a5c5ada12062155c626dd7d79d4a70083b52561654861a085d78c1c766`. It reproduces the qualified source tree `f52c69ed8e9540a3b8793f7e13c4edb21e563e2c` from RL02C tree `7baa1d04fce3d4c51d40e0b950d757cfdfa5e8d1`. The filtered overlay yields `83dc3d1145da1dc1d5be398a7431cc0b7afb6d2d`. Its included files match qualified source contents, with public file modes retained for existing paths and data/test sources stored as regular files.

dombom645 authorized the original fast core, x64 JIT, and whole-call contributions under the project's GPLv3 framework. That authorization covers the contributor's work. Third-party notices and rights in game-related material remain separate.
