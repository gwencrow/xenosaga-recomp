# Changelog

Notable changes to Xenosaga Episode I: Recompiled are recorded here.

## Project closeout

Active development has concluded. The [README](README.md) recommends Project Zohar for playing Xenosaga on PC.

- The [research collection](research/README.md) preserves two C6 source patches for the fast VU1 core, x64 JIT and replay controls. Together they reconstruct the frozen C6 research tree.
- The [whole-call notes](research/a08d-whole-call/README.md) record the D0–D2 design, directed testing, unresolved timing and compatibility questions, and the shared MPEG-2 symptom. The collection also includes the synthetic GS pressure fixture used during D2 qualification.
- The [launcher research](research/recomplauncher/README.md) includes an RL02D source overlay for standalone preparation, dependency acquisition and Play. It carries an unresolved dependency inventory. Clean-system installation, distribution and catalog integration remained unfinished.
- The research collection credits dombom645 for the original fast VU1 core, x64 JIT and whole-call work, and records the subsequent port integration, fixes and qualification.
- The closeout changes publish source and documentation for reference. The runtime and launcher shipped by the repository retain their existing behavior.

## Public development baseline before closeout

### VU1 performance

- Integrated the qualified native VU1 performance work into the runtime patch. It adds four-lane native
  arithmetic, batched flag commits, static readiness pre-checks and VIF1 UNPACK fast paths.
- Added experimental, opt-in register-local VU1 regions (`PS2X_VU1_REGIONS=1` with a locally generated region
  unit). They add dynamic-pair bridges, supplementary region heads, conservative cross-block flag deferral,
  fused readiness tests and redundant readiness-store elimination. The standard launcher's **Optimize**
  option generates plain native blocks from local gameplay. A build with a region unit uses its plain block
  table when the variable is unset.
- Added the region generator, schedule analyzer and dump parser (`tools/vu1regiongen.py`, `tools/vu1analyze.cpp`,
  `tools/vu1dumpparse.py`). They reproduce the qualified translation units byte for byte from the same private
  inputs.
- Fixed `tools/vu1gen.py`. It now validates VBL records (truncation, pair range, key) and keeps every issued FMAC
  flag entry, because budget-bounded VU1 calls can observe the pending flag ring.
- Region code identity is process-unique, so a recycled interpreter address can no longer reuse a stale
  member-word check.
- Host-time profiling is now opt-in with `PS2X_PROFILE=1`.
- Linux replay qualification under the canonical flag-equivalence contract passed 333/333 comparisons and
  72/72 code-lifetime trials on the qualified region build and again on the integrated source. See
  [VU1 regions](docs/VU1_REGIONS.md) for the contract and Linux replay timings.
- In matched Windows trials (i9-13900K, RTX 4090, Vulkan 1024×896 X16, eight GS workers, audio on), the S2
  Woglinde cutscene window ran at 28.5–28.8 FPS vs 27.0–27.3 FPS with the previous experimental region build.
  S1 gameplay reached the 30 FPS cap in both builds. Each route had two runs per build.

### Graphics

- Added an experimental Vulkan renderer based on paraLLEl-GS (`renderer = vulkan`), using the game's raw GIF stream.
- Added native resolution (X1), genuine 2x per-axis internal rasterization (X4), and additional X8/X16 sampling modes.
- The Vulkan renderer did not exhibit the OpenGL vertical shadow streaking in the tested scenes.
- Vulkan initialization failures are explicit. Automatic fallback is disabled by default and can be enabled through `vulkan_fallback`.
- Added staged Vulkan device shutdown and diagnostics, correcting a shutdown hang observed during development.
- Added opt-in GS capture and offline replay. Captures contain game data and must remain private.

### Runtime

- Fixed silent truncation of DMA source chains exceeding 4,096 tags, which could cause persistent texture and UI corruption or gameplay stalls. DMA traversal now continues to the terminating tag, with cycle detection and bounded safety guards.
- Validated the isolated DMA correction through 34 regression checks, sanitizer testing and native Windows OpenGL gameplay. The previously observed Woglinde graphical corruption was not reproduced, and 22 long DMA chains completed without reported truncation.

- Corrected SIF RPC callback stack handling to prevent synthetic stack writes from overwriting guest scene resources. RPC callbacks now use the caller's guest stack, addressing corruption responsible for missing EXIT and EVS markers in Woglinde.
- Added regression coverage for RPC guest stack preservation.

### Build and testing

- Added a portable native Windows x64 build backend with support for
  Vulkan, OpenGL and CPU rendering ([PR #57](https://github.com/gwencrow/xenosaga-recomp/pull/57)).
  Native compilation no longer requires MSYS2 or WSL when using the
  explicitly configured portable toolchain.
- Added native executable and DLL dependency validation, runtime
  revision verification and portable build-cache safeguards.
- Passed 33 Python regression tests and 32 native runtime qualification
  cases. Native Windows ISO-to-game compilation and attended Vulkan
  gameplay were successfully tested on an NVIDIA RTX 4090.
- Documented the mandatory game-free distribution policy for future
  installer and RecompLauncher integration.
- Added pinned paraLLEl-GS dependency acquisition and optional Vulkan compilation through the WSL2 build workflow.
- Added regression suites for GIF ingress, Vulkan device integration, display, shutdown, rendering paths, capture and replay.
- Added reproducible synthetic fixture generators.
- Existing unrelated runtime and GS regression failures remain unchanged.

### Known limitations

- Vulkan gameplay has been validated on Windows 11 with an NVIDIA GeForce RTX 4090. Other GPU and driver configurations remain untested.
- The tested Woglinde cutscene window remains below 30 FPS. Sustained 30 FPS across the game remains unverified.
- Audio synchronization, runtime timing and frame pacing remained unresolved.
- Remaining graphical artifacts in tested Vulkan builds include a small line beside the title menu and Woglinde
  holographic terminal overflow and flicker.
- Vulkan currently supports up to genuine 2x internal resolution.
- The portable native Windows backend supports Vulkan. The standard Windows
  launcher builds OpenGL and CPU. Automated portable dependency provisioning
  was tested separately in the standalone launcher research.
- Broader gameplay and full-game compatibility remained unverified.

## 2026-11-26

### Development validation

- Successfully compiled and tested a fresh Windows runtime incorporating the merged November 25 corrections.
- Confirmed functional OpenGL gameplay and normal shutdown in attended baseline testing.
- Reproduced residual character-shadow streaking in the OpenGL renderer at native and 3x internal resolution.
- Observed native-resolution game FPS samples ranging from 16.4 to 28.8 on an Intel Core i9-13900K and NVIDIA RTX 4090.

### Experimental research

- Extended standalone paraLLEl-GS Vulkan validation on Linux and native Windows using NVIDIA hardware.
- Demonstrated genuine 2x per-axis internal GS rasterization and 2x output with additional antialiasing in controlled test workloads.
- Identified and tested a correction for resource allocation when requested sample counts exceed device capabilities.
- Identified potential performance improvements through persistent GS state and reduced unnecessary synchronization and readback.
- Continued investigation of native VU1 dispatch, interpreter fallback, CPU-side execution overhead and VIF1 synchronization.

At this point in development, Vulkan gameplay integration was still experimental and had yet to enter the public
runtime. Outstanding cross-device rendering differences required further validation. The standalone renderer
measurements apply to controlled workloads.

Related issues: [#6](https://github.com/gwencrow/xenosaga-recomp/issues/6), [#7](https://github.com/gwencrow/xenosaga-recomp/issues/7), [#11](https://github.com/gwencrow/xenosaga-recomp/issues/11), [#23](https://github.com/gwencrow/xenosaga-recomp/issues/23).

## 2026-11-25

### Runtime

- Corrected PACKED GIF Q latching, preserving the distinction between the GIF unpacker's internal Q value and the GS vertex latch. ([#29](https://github.com/gwencrow/xenosaga-recomp/pull/29))
- Corrected asynchronous GS presentation ordering. Menu flashing was eliminated in the tested configurations. ([#30](https://github.com/gwencrow/xenosaga-recomp/pull/30))
- Corrected integer triangle rasterization coverage in the CPU renderer, preserving fractional vertex coordinates and consistent edge ownership. ([#31](https://github.com/gwencrow/xenosaga-recomp/pull/31))
- Corrected GS presentation FPS counting in synchronous and asynchronous modes. This is an instrumentation correction rather than a rendering performance optimization. ([#32](https://github.com/gwencrow/xenosaga-recomp/pull/32))

### Build and testing

- Added generated function registrar validation to assembly, build, installation and staging workflows. ([#28](https://github.com/gwencrow/xenosaga-recomp/pull/28))
- Expanded regression coverage for GIF Q latching, triangle rasterization, presentation ordering and FPS counting.
- The integrated host regression suite passed 50 of 57 tests, with seven previously identified GS failures remaining unchanged.
- All 12 port-specific host checks and seven registrar regression tests passed.

### Known limitations

- Existing GS texture visibility, CLUT caching and memory alias regression failures remain unresolved.
- CPU triangle coverage improvements do not establish complete hardware rasterization equivalence.
- Broader gameplay validation remains necessary.

## 2026-11-24

### Runtime

- Fixed severe vertical shaking on the title screen at 1x internal resolution by presenting every row of the game's full-height framebuffer. The tested in-engine cutscenes also presented stably at 1x. ([#13](https://github.com/gwencrow/xenosaga-recomp/issues/13))
- Added strict validation of native VU1 blocks against the interpreter.
- Added ABI compatibility checks to prevent linking incompatible native block objects.
- Restricted experimental whole-program VU1 execution to offline replay.
- Validated native block execution across 3,600 captured calls on both Linux and Windows, with matching architectural state, GIF output and cycle counts.

### Build and testing

- Added a Debian WSL2 build workflow for Windows x64 using MinGW-w64 and FFmpeg.
- Added build preflight checks, repeatable executable relinking, DLL dependency verification and local staging tools.
- Added host regression tests and automated VU1 replay and gameplay comparison tools.
- Updated the launcher to skip automatic tuning when the training recording is unavailable. Manual optimization remains available after gameplay.
- Completed a Windows gameplay smoke test of the integration contribution.

### Performance

Controlled gameplay comparisons on the validated development baseline showed the following improvements with locally generated native VU1 blocks:

| Scene | Interpreter | Native blocks | Speedup |
|---|---:|---:|---:|
| Exploration (1x) | 85.1 s | 53.3 s | 1.60x |
| Exploration (3x) | 85.3 s | 52.5 s | 1.62x |
| Later gameplay (1x) | 61.9 s | 40.3 s | 1.54x |
| Later gameplay (3x) | 58.8 s | 46.3 s | 1.27x |

Test system: Intel Core i9-13900K, NVIDIA RTX 4090, 64 GB RAM, Windows 11, OpenGL.

These results represent one recorded route with one paired trial per resolution, not a full-game benchmark or a guaranteed improvement on every system.

### Documentation

- Updated the README, project banner and gameplay screenshots.
- Added the [WSL2 build guide](docs/BUILD_WSL.md) and [VU1 performance documentation](docs/VU1_PERFORMANCE.md).
- Clarified installation, manual optimization and known compatibility limitations.

### Known limitations

- Mild title-screen shaking at 3x was visible in both the original and corrected presentation modes.
- Mild flickering and bottom-edge artifacts in pre-rendered cutscenes remain unresolved. Bottom-edge artifacts were observed with both original and corrected native-resolution presentation.
- Demanding scenes remain below the 30 FPS target.
- In-engine cutscenes can exhibit significant audio desynchronization.
- Seven existing GS regression tests remain unresolved.
- Full Windows launcher installation and full-game compatibility have not been validated.

Related pull requests: [#1](https://github.com/gwencrow/xenosaga-recomp/pull/1), [#2](https://github.com/gwencrow/xenosaga-recomp/pull/2), [#3](https://github.com/gwencrow/xenosaga-recomp/pull/3).

## Earlier development

The original port was developed by [BeyondNeteros](https://github.com/BeyondNeteros/xenosaga-recomp-FREE-TO-USE). Earlier development history is preserved in Git. This changelog begins with the continued development of the fork.
