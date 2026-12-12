# PS2Recomp upstream research

These candidates are identified against PS2Recomp `e5636981a1c9de368f6b71e819c3dc188dfedbf4`. The qualification described here used the port's pinned runtime and synthetic or retained test inputs. Compatibility with newer upstream revisions remains untested.

| Candidate | Reusable unit and evidence |
| --- | --- |
| Decoded VU1 and x64 JIT | [C6 sources](../a08c-fast-vu1/README.md) preserve fast decoding, executable publication, fallback and ownership. Review decoded and native backends independently for host and title coverage. |
| VU pipeline and flags | Delayed Q/P and flag publication, bounded return visibility, exact FMAC rounding and underflow, and identity-aware decode invalidation. Preserve arithmetic, assembly ABI, lifecycle and negative controls used for C6. |
| GIF and XGKICK scheduling | Progressive PATH1, stop/restart and safe pending transfer handling are in C6. [D2](../a08d-whole-call/README.md) documents checked native-prefix handoff under actual queue pressure. D2 program selectors and kernels need a separate provenance review. |
| DMA traversal | Follow terminating tags and guard corrupt loops without truncating valid long chains. The public runtime change includes targeted scratchpad and long-chain tests. [DMA commit](https://github.com/gwencrow/xenosaga-recomp/commit/1ce89536c77c1ed5167e34ba8a618b90d1191606) |
| SIF RPC stack | Invoke callbacks with the suspended caller's guest stack and outgoing argument area. Review ABI and scheduler assumptions together with the scheduler-backed regression tests. [RPC commit](https://github.com/gwencrow/xenosaga-recomp/commit/b9c2f2aa17384044b7f6e4d1581b8c81db8206a2) |
| PACKED register and Q latch | Keep ST/Q latching and RGBAQ consumption consistent in the GS frontend. The public changes include a focused regression. [Q-latch commit](https://github.com/gwencrow/xenosaga-recomp/commit/87020b03105e90551c9e53b4541cab14abb55e94) |
| GS presentation and Vulkan | Preserve complete frames, asynchronous ordering, synchronous frame counts, explicit initialization failure, GIF ingress and shutdown ordering. Review the GS device interface separately from port presentation policy and the licensed renderer implementation. [Ordering commit](https://github.com/gwencrow/xenosaga-recomp/commit/90da947813a7762fc519a1a859c35137e8aa2b30) · [Vulkan commit](https://github.com/gwencrow/xenosaga-recomp/commit/3c221420f69eb638dc45f182e7cf1649a860f766) |
| Replay and diagnostics | The C6 replay controls assert mode selection and dispatch reach. The [synthetic GS pressure fixture](../a08d-whole-call/gs-pressure/README.md) preserves the queue control used with CPU, test-device and Vulkan runs. Retain observations and fixture generators separately from captured inputs or derived registration tables. |

The C6 layers, synthetic fixtures and [microstore digest helper](../a08d-whole-call/image-digest/README.md) can be studied as source. The whole-call notes preserve the timing contract, image invalidation and fallback findings. See the [Vulkan license notes](../../docs/VULKAN.md#licenses) for the renderer and dependency notices.
