# Synthetic GS queue pressure fixture

[Source](gs_pressure.cpp) · [GPLv3](../../COPYING)

This Xenosaga Recompiled test was written for the December 2026 D2
qualification. The file is the exact `gs_pressure.cpp` from that run,
with SHA-256 `62be44116874c8a946ff62fa7a27a4d9edac5a16db0a4089e3592aeaf0ffd050`.
It constructs GIF packets in memory from counters and checks producer
waits, ordered byte delivery and queue draining. It needs no ISO, VU
microprogram, capture or other game input.

The fixture uses the existing port runtime's GS interfaces. The source
can be checked with a C++20 compiler against the headers of the
[B0 port runtime](../../PROVENANCE.md) using the following command.

```sh
g++ -std=c++20 -pthread -Wno-attributes -fsyntax-only \
    -I "$PS2RECOMP/ps2xRuntime/include" gs_pressure.cpp
```

For execution it needs the same runtime libraries and link flags as a
game-free `vu1_replay` target from that runtime. The original executable
was linked against D2 for the historical run. The `device` and `cpu`
tests expect exit 0. `no-pressure` and `reorder` expect exit 1. The
`vulkan` test expects exit 0 with a compatible Vulkan build and driver,
and exit 3 if the device is unavailable.

The recorded Linux and native Windows results exercise this fixture's
queue and renderer checks. D2's combined native-prefix and transfer
timing tests used a separate harness. See the [whole-call notes](../README.md).
