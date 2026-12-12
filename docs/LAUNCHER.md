# Launcher and installation

The [standard Windows launcher](../README.md#standard-windows-launcher-installation)
builds the OpenGL and CPU versions from your own USA Episode I ISO. It uses
MSYS2 for its build tools. Its **Optimize** button builds plain native VU1
blocks from routines recorded locally during play.

The [portable native Windows backend](DEVELOPMENT.md#portable-native-windows-build)
introduced in PR #57 can also build the experimental Vulkan renderer. This
workflow uses explicitly configured tools and dependency sources.
The [WSL2 guide](BUILD_WSL.md) covers cross-compiling the Windows runtime.

## Standalone launcher research

The [RL02D source overlay](../research/recomplauncher/README.md) preserves the
separate standalone GUI, local preparation and Play backend, pinned dependency
acquisition, and interruption and recovery work. Native Windows testing covered
dependency acquisition and recovery in a qualification harness. The overlay
ships a default dependency inventory with unresolved entries. The clean
consumer install, release package and RecompLauncher catalog entry were unfinished
when active development ended.

For downstream changes, keep the [distribution policy](DISTRIBUTION.md) with
the build. The ISO, extracted files, generated code and playable executable
belong in the user's local installation.
