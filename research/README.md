# Xenosaga Recompiled research closeout

Active development of Xenosaga Episode I: Recompiled has ended following the release of [Project Zohar](https://github.com/OpokXeno/project-zohar). This collection preserves source and results for developers working on PS2 recompilation.

| Research | Contents |
| --- | --- |
| [Fast VU1 core and x64 JIT](a08c-fast-vu1/README.md) | C6 runtime and replay patches, reconstruction, correctness and measured subsystem results |
| [Experimental whole-call VU1](a08d-whole-call/README.md) | D0–D2 design, source for the microstore digest and synthetic GS pressure test, and unresolved qualification |
| [Launcher and installation](recomplauncher/README.md) | RL02D source overlay, native acquisition and recovery results, and unfinished release steps |
| [PS2Recomp upstream candidates](upstream/README.md) | Transferable runtime fixes and their validation scope |

Original port development by [BeyondNeteros](https://github.com/BeyondNeteros). Generic fast VU1 core, x64 JIT and original whole-call implementation contributed by [dombom645](https://github.com/dombom645). Subsequent Xenosaga Recompiled work supplied integration, correctness and qualification.

The [provenance record](PROVENANCE.md) identifies the tested trees and patch bases. Verify the files from this directory with `sha256sum -c SHA256SUMS`. The research source uses the project's [GPLv3 license](COPYING). See the [distribution policy](../docs/DISTRIBUTION.md) for downstream packaging.
