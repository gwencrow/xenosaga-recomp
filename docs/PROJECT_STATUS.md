# Project status

Active development of Xenosaga Episode I: Recompiled has concluded. The
[README](../README.md) explains the decision and recommends Project Zohar for
playing Xenosaga on PC. This page records where the work stopped.

## In the repository

- Native VU1 blocks and an opt-in path for locally generated register-local
  regions. The standard launcher's Optimize option builds plain native
  blocks. [VU1 performance guide](VU1_PERFORMANCE.md)
- Experimental Vulkan rendering through paraLLEl-GS, with OpenGL and CPU
  alternatives. Attended Vulkan testing covered specified early-game scenes
  on an RTX 4090 under Windows 11. The OpenGL history includes attended
  baseline gameplay, targeted runtime checks and earlier block performance
  comparisons. [Vulkan guide](VULKAN.md)
- The MSYS2 launcher and manual WSL2 and native Windows build workflows. The
  native Windows backend can build Vulkan with tools and dependencies
  configured by the developer. [Launcher guide](LAUNCHER.md)
- Runtime fixes for long DMA source chains, SIF callback stack ownership,
  GS register latching and presentation ordering. The changelog and upstream
  notes preserve the individual changes and their test scope.
  [Changelog](../CHANGELOG.md) · [Upstream research](../research/upstream/README.md)

## Research

- The opt-in [C6 fast VU1 core and x64 JIT](../research/a08c-fast-vu1/README.md)
  has source and replay controls. Warm headless replay improved over the
  tested region builds on both hosts, while cold replay was slower.
- The [D2 whole-call experiment](../research/a08d-whole-call/README.md) has
  directed timing, comparison and fallback findings. The attended gameplay
  comparison lacked matched input, deterministic route replay failed, and
  longer active runs were incomplete. It reached neither full-game
  qualification nor approval for default enablement.
- The [RL02D standalone installer](../research/recomplauncher/README.md)
  preserves source for managed preparation, Play and dependency acquisition.
  The production dependency inventory, clean consumer install and catalog
  submission remained unfinished.

## Earlier roadmap and unresolved work

| Area | Status at closeout |
| --- | --- |
| Audio and frame delivery | Audio drift, uneven frame delivery, and a shared MPEG-2 symptom remain unresolved. Demanding scenes can run below 30 FPS. [Audio and pacing #5](https://github.com/gwencrow/xenosaga-recomp/issues/5) · [Runtime performance #6](https://github.com/gwencrow/xenosaga-recomp/issues/6) |
| Graphics performance and accuracy | Vulkan improved the tested shadow scenes. A title-menu line and Woglinde holographic terminal overflow and flicker remained visible in tested builds. Broader GPU and driver compatibility remained unverified. [Graphics #7](https://github.com/gwencrow/xenosaga-recomp/issues/7) · [GPU compatibility #43](https://github.com/gwencrow/xenosaga-recomp/issues/43) |
| Full-game validation | Early-game areas were tested. A full playthrough and wider compatibility assessment remained unfinished. [Compatibility #16](https://github.com/gwencrow/xenosaga-recomp/issues/16) |
| Presentation and options | Widescreen remained experimental with incomplete HUD and menu scaling. Higher frame rates, voice selection, and more configurable enhancements remained proposals. [Widescreen #14](https://github.com/gwencrow/xenosaga-recomp/issues/14) · [Frame rates #44](https://github.com/gwencrow/xenosaga-recomp/issues/44) · [Voices #45](https://github.com/gwencrow/xenosaga-recomp/issues/45) · [Presets #46](https://github.com/gwencrow/xenosaga-recomp/issues/46) |
| Installation | Native Windows Vulkan compilation landed as a manual workflow. Standard launcher Vulkan integration and a RecompLauncher release remained unfinished. [Installation #8](https://github.com/gwencrow/xenosaga-recomp/issues/8) · [Vulkan launcher #42](https://github.com/gwencrow/xenosaga-recomp/issues/42) · [RecompLauncher #54](https://github.com/gwencrow/xenosaga-recomp/issues/54) |
