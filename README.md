# Xenosaga Episode I: Recompiled

<p align="center">
  <img src="docs/images/banner.png" alt="Xenosaga Episode I: Recompiled" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/development-active-blue" alt="Active development">
  <img src="https://img.shields.io/badge/platform-Windows_x64-blue" alt="Windows x64">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPLv3-green" alt="GPLv3"></a>
</p>

An unofficial native PC port of **Xenosaga Episode I: Der Wille zur Macht**,
focused on game preservation, graphical and performance improvements,
support for modern hardware, and additional modifications.

**No game files or precompiled game-derived executables are distributed.**
Users must supply their own legally obtained game ISO. See the
[distribution policy](docs/DISTRIBUTION.md).

Built using [PS2Recomp](https://github.com/ran-j/PS2Recomp) and continuing
the original port developed by
[BeyondNeteros](https://github.com/BeyondNeteros/xenosaga-recomp-FREE-TO-USE).

**Status.** Tested early-game areas are playable. A full playthrough
and a clean-system installation with the standard Windows launcher still
need validation.

**Vulkan is the primary focus of ongoing graphics and performance development.**
OpenGL and CPU rendering remain available as alternatives.

[Getting Started](#getting-started) ·
[Screenshots](#screenshots) ·
[Features](#features) ·
[Performance](#performance) ·
[Roadmap](#roadmap) ·
[Documentation](#documentation)

## Getting Started

### Requirements

- Your own legally obtained copy of Xenosaga Episode I (USA, `SLUS-20469`) in ISO format
- Windows 10 or 11 (64-bit)
- AVX2-capable processor
- Approximately 10 GB of available storage
### Graphics Requirements

| Renderer | Requirements | Status |
|---|---|---|
| Vulkan (paraLLEl-GS) | Compatible Vulkan GPU and driver | Primary development focus; experimental |
| OpenGL | OpenGL 4.5 with fragment shader interlock | Alternative renderer; limited recent validation |
| CPU | AVX2-capable processor | Software rendering fallback |

Vulkan gameplay has been validated on an NVIDIA RTX 4090 under Windows 11.
Broader GPU and driver compatibility remains unverified.

Recent graphics accuracy and performance improvements have primarily
been validated using Vulkan. OpenGL may exhibit performance limitations
and graphical issues not observed in the tested Vulkan builds.

### Standard Windows Launcher Installation

The standard Windows launcher currently builds the OpenGL and CPU
renderers. For the Vulkan development build, follow the separate
instructions below.

1. [Download the project ZIP](https://github.com/gwencrow/xenosaga-recomp/archive/refs/heads/master.zip) and extract it.
2. Open [`Xenosaga Launcher.bat`](Xenosaga%20Launcher.bat).
3. Select **Choose disc image...** and open your game ISO.
4. Select **Install build tools**.
5. Select **Build the game**. The launcher compiles the game locally from your disc image.
6. Once the build finishes, select **PLAY**.

For better performance, play through some gameplay areas and battles,
close the game, then select **Optimize**. This builds faster versions of
VU1 routines recorded during play. You can repeat it as you explore new areas.

If the Windows build tools fail to install, see the
[alternative WSL2 build guide](docs/BUILD_WSL.md).

### Vulkan Renderer (Primary Development Focus)

The experimental Vulkan renderer uses paraLLEl-GS and is the primary
target for ongoing graphics accuracy and performance improvements.
It supports up to 2× internal resolution with additional antialiasing modes.

A native Windows Vulkan build backend has been successfully tested.
Integration into the standard Windows launcher and RecompLauncher
remains in development. The WSL2 workflow remains available.

See the [Vulkan renderer guide](docs/VULKAN.md) for build instructions,
configuration and compatibility details.

## Screenshots

<table>
  <tr>
    <td align="center"><img src="docs/images/exploration.png" alt="Exploration" width="400"><br>Exploration</td>
    <td align="center"><img src="docs/images/combat.png" alt="Combat" width="400"><br>Combat</td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/cinematic.png" alt="In-engine cinematic" width="400"><br>In-engine cinematic</td>
    <td align="center"><img src="docs/images/menu.png" alt="Game interface" width="400"><br>Game interface</td>
  </tr>
</table>

*Screenshots from a development build of the native PC port.*

## Features

- Native Windows x64 execution with integrated VU1 performance improvements
- High-resolution Vulkan rendering through paraLLEl-GS (experimental)
- Alternative OpenGL and CPU renderers
- Fullscreen and experimental widescreen support
- Keyboard and controller support
- Optional battle fast-forward and gameplay settings
- Built-in FPS counter and screenshot capture

### Recent development highlights

- Restored missing environmental indicators in the Woglinde.
- Improved character shadow rendering in tested Vulkan scenes.

### Current development focus

Development is currently focused on further runtime performance
improvements and a simpler installation experience.

Native Windows Vulkan compilation has been successfully tested.
Work toward streamlined installation and RecompLauncher integration
is ongoing, alongside validation of additional VU1 performance
improvements.

Audio synchronization, frame pacing and broader gameplay compatibility
remain important priorities.

## Performance

[PR #48](https://github.com/gwencrow/xenosaga-recomp/pull/48) integrated
faster native VU1 execution for graphics routines. The standard launcher’s
**Optimize** option builds plain native VU1 blocks. Experimental register-local
regions require a separate local generation step and explicit activation
with `PS2X_VU1_REGIONS=1`. See the
[VU1 region guide](docs/VU1_REGIONS.md).

### Latest recorded Windows trials

| Tested window | Integrated experimental region build | Previous experimental region build |
|---|---:|---:|
| S1 gameplay (30 FPS cap) | 30.0 FPS | 30.0 FPS |
| S2 Woglinde cutscene | 28.5–28.8 FPS | 27.0–27.3 FPS |

Two runs per build for each route, using matched game progress on an
Intel Core i9-13900K and NVIDIA RTX 4090 with Windows 11, Vulkan at
1024×896 with X16 antialiasing, eight graphics workers and audio enabled.
The cutscene remained below 30 FPS. Sustained 30 FPS across the game
remains unverified.

These results apply to the tested Vulkan builds. Equivalent performance
has not been established for the current OpenGL renderer.

### Earlier comparisons

Earlier development benchmarks showed improvements from 18.2 to 30.0 FPS in demanding
gameplay and 17.1 to 28.7 FPS in a Woglinde cutscene, comparing an
earlier development build with an experimental build. Those recorded
windows used the hardware and Vulkan settings above. For the separate
OpenGL interpreter-to-native-block comparisons, see the
[native VU1 validation guide](docs/VU1_PERFORMANCE.md).

## Controls

Controllers are supported alongside keyboard input.

| Keyboard | PS2 |
|---|---|
| WASD / Arrow keys | Movement |
| X / Space | Cross |
| C / Esc / Backspace | Circle |
| Z | Square |
| V | Triangle |
| Q / E | L1 / R1 |
| Shift | L2 / R2 |
| Enter | Start |
| Tab | Select |

| Shortcut | Function |
|---|---|
| F3 | FPS counter |
| F4 | Scaling filter |
| F5 | Aspect ratio |
| F11 / Alt+Enter | Fullscreen |
| F12 | Screenshot |

Graphics, audio and gameplay settings can be configured through
`settings.ini` next to the game executable.

## Known Issues

- Cutscene audio can drift out of sync, and frame delivery can be uneven even at the 30 FPS cap.
- Demanding scenes can fall below 30 FPS.
- Both tested Vulkan region builds showed a small line beside the title menu and overflow
  and flicker on Woglinde holographic terminals.
- Experimental widescreen with incomplete HUD and menu scaling.
- Limited hardware and full-game compatibility testing.

See the [issue tracker](https://github.com/gwencrow/xenosaga-recomp/issues)
for individual bugs, technical details and development progress.

## Roadmap

The long-term goal is a faithful, modern PC experience that retains the
original game's identity while taking advantage of modern hardware.

### Core Development

Audio synchronization, runtime timing and frame pacing are the next
major runtime priorities.

- [x] Major native runtime performance improvements
- [x] Experimental Vulkan renderer
- [ ] [Audio synchronization, runtime timing and frame pacing](https://github.com/gwencrow/xenosaga-recomp/issues/5)
- [ ] [Stable 30 FPS throughout the game](https://github.com/gwencrow/xenosaga-recomp/issues/6)
- [ ] [Further graphics performance improvements](https://github.com/gwencrow/xenosaga-recomp/issues/7)
- [ ] Graphics accuracy improvements
- [ ] [Full-game compatibility testing](https://github.com/gwencrow/xenosaga-recomp/issues/16)

### Planned Enhancements

- [ ] [True widescreen support](https://github.com/gwencrow/xenosaga-recomp/issues/14)
- [ ] [60 FPS and higher frame rates](https://github.com/gwencrow/xenosaga-recomp/issues/44)
- [ ] [Japanese and English voice selection](https://github.com/gwencrow/xenosaga-recomp/issues/45)
- [ ] [Configurable enhancements and graphics presets](https://github.com/gwencrow/xenosaga-recomp/issues/46)

### Installation and Compatibility

- [ ] [Improved installation experience](https://github.com/gwencrow/xenosaga-recomp/issues/8)
- [ ] [Vulkan support in the standard launcher](https://github.com/gwencrow/xenosaga-recomp/issues/42)
- [ ] [RecompLauncher integration](https://github.com/gwencrow/xenosaga-recomp/issues/54)
- [ ] [Broader GPU and driver compatibility](https://github.com/gwencrow/xenosaga-recomp/issues/43)

## Documentation

### Building and Configuration

- [WSL2 Build Guide](docs/BUILD_WSL.md)
- [Vulkan Renderer](docs/VULKAN.md)

### Technical Documentation

- [Development Guide](docs/DEVELOPMENT.md)
- [VU1 Performance and Validation](docs/VU1_PERFORMANCE.md)
- [VU1 Regions and Flag Equivalence](docs/VU1_REGIONS.md)
- [Changelog](CHANGELOG.md)

## Contributing

Contributions, gameplay testing and bug reports are welcome.

- [Contribution Guide](CONTRIBUTING.md)
- [Development Issues](https://github.com/gwencrow/xenosaga-recomp/issues)
- [Code of Conduct](CODE_OF_CONDUCT.md)

When reporting an issue, please include your hardware, graphics settings,
build version and steps to reproduce it.

Do not upload game files, generated game code, memory dumps or other
proprietary game data.

## Credits

- [BeyondNeteros](https://github.com/BeyondNeteros): Original port development
- [OpokXeno and contributors](https://github.com/OpokXeno/xsg-i-decomp): Xenosaga Episode I decompilation, technical documentation, and reverse-engineering research.
- [Xenosaga Episode I Linux port](https://github.com/xenosagaport/xenosaga-ep1-port): Architectural reference for native VU1 execution research. No source code from this port was incorporated during the performance integration.
- [PS2Recomp](https://github.com/ran-j/PS2Recomp): Recompilation framework
- [paraLLEl-GS](https://github.com/Arntzen-Software/parallel-gs) and [Granite](https://github.com/Themaister/Granite): Vulkan GS renderer (optional)
- [FFmpeg](https://ffmpeg.org/): Multimedia decoding

## Image Credits

- Gameplay screenshots show Xenosaga Episode I and are included to document the port. The underlying game imagery belongs to its respective rights holders.
- The banner incorporates [Blue gas giant](https://commons.wikimedia.org/wiki/File:Blue_gas_giant.png) by [unnamed](https://opengameart.org/users/unnamed), originally published in the [16 Planet Sprites](https://opengameart.org/content/16-planet-sprites) collection on OpenGameArt. The planet artwork is dedicated to the public domain under [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) and has been adapted for the project banner.

Third-party imagery retains its respective copyright and licensing status and is not relicensed under the software GPLv3 license.

## License

Copyright (C) 2026 BeyondNeteros and contributors.

The code in this repository (the port code, launcher, tools and the
PS2Recomp runtime patch) is free software: you can redistribute it and/or
modify it under the terms of the **GNU General Public License, version 3**
(see [`LICENSE`](LICENSE)), the same license as
[PS2Recomp](https://github.com/ran-j/PS2Recomp), which this port builds on and
patches. Parts of the movie decoder's MPEG tables come from FFmpeg
(LGPL 2.1 or later), credited in that file. `patches/parallel-gs.patch`
modifies paraLLEl-GS and is provided under paraLLEl-GS's license
(LGPL 3.0 or later). paraLLEl-GS, Granite (MIT), volk (MIT) and
Vulkan-Headers (Apache 2.0 / MIT) are fetched separately and keep their own
licenses. See the [Vulkan renderer guide](docs/VULKAN.md#licenses).

The license covers this project's own code only:

- **Xenosaga Episode I is not included and not licensed here.** The game, its
  code, data, movies and audio, and anything generated from them (such as the
  recompiled C++ the launcher builds on your PC), belong to their owners
  (Bandai Namco / Monolith Soft). You need your own copy of the game. Don't
  share game files or builds that contain them.
- The game decompilation used as a reference during development is not part
  of this repository and is not covered by this license.

This is an unofficial fan project and is not affiliated with Bandai Namco
or Monolith Soft.
