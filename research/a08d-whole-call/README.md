# D2 experimental whole-call VU1

dombom645's D0 implementation predicts eligible resumed calls by running a specialized native kernel over staged VU state and data. It models a batch through vertex operations and GIF submission. Cold shapes run on the timed engine so the prediction can be checked and timing learned. An admitted warm call can commit the prediction. Unsupported entries, live deferred state, exceptional numeric results, unlearned shapes and unsafe budgets use timed execution. Compare mode checks predictions against timed execution.

D1 made state- or timing-failed keys stay rejected, required complete code and data extents, routed dual transfers and unresolved morph cases through the timed engine, removed an AVX dependency from the readiness check, and tightened host floating-point and remaining-cycle admission. D2 identifies the entire 16 KiB microstore and matches its recognized family to the resume PC and VI15. Cache identity follows the tracked memory instance, extent and generation. Timing keys compare their semantic fields even when hashes collide. Unrecognized images and contexts retain the timed path.

For supported dual-XGKICK families, D2 executes the arithmetic prefix natively only when the learned checkpoint matches the incoming state. It restores the required lazy flag state and lets the timed path issue and progress the two transfers under GIF arbitration. That preserves packet bytes and order, issue and acceptance times, bounded progress, pending transfer state and renderer queue waits. D2 corrected morph cursor accounting and tightened prebuilt-packet overlap guards. Certain character morph cases remain timed. These mechanisms depend on the timed runtime's ordering contract.

D2 was an opt-in experiment. The frozen research branch used
`PS2X_VU_WHOLE=1` on the fast VU1 path and defaulted to off. The
[source identities](../PROVENANCE.md) document the frozen trees. The
historical implementation, including game-specific selectors and kernels,
was kept in the project's private research records.

## Preserved source

- [VU1 microstore SHA-256 helper](image-digest/README.md). This exact
  extract from D2's integration takes a complete microstore and returns
  a digest. The title's image identities and dispatch rules are outside
  the extract.
- [Synthetic GS queue pressure fixture](gs-pressure/README.md). This
  unchanged test constructs its own packets and exercises the existing
  GS queue. It can be inspected independently of the whole-call engine.

The results below describe the historical D2 builds and test suites.
The two source artifacts have the narrower scope described on their pages.

## Evidence and limits

| Gate | Result |
| --- | --- |
| Deterministic Linux comparisons | Directed state, cycles, deferred readiness, kick-time memory, ordered GIF and PATH1 timing matched. D0 reproduced a lost pending transfer. Collision, replacement, fallback and supported morph controls exercised the boundaries. |
| Native Windows fixtures | CPU, test-device and Vulkan renderer pressure controls, ingress and draw/readback passed. The dual-timing return remained partial overall. Both directed dual-kick families used native execution with queue waits and exact comparison, and native-off controls failed the coverage criterion as expected. |
| Fresh interpreter-origin replay | Eight closed captures supplied 1,000 calls for each of two rare targets. Both 2,000-call D2 comparisons reported zero differences. Production mode applied 1,679 calls natively and the separate verification mode compared 1,915 predictions. |
| Gameplay counters | One earlier production statistics snapshot recorded 69,834,887 applications from 74,448,896 recognized attempts. A separate verification snapshot reported 2,057,244 comparisons from 2,097,152 recognized attempts with zero mismatches. These describe different runs and do not measure frame performance. |
| Attended comparison | Nine short sessions reached the same ordered checkpoints with differing input and elapsed work. Median observed game/VSYNC FPS was 30/60 in all arms. Guest intervals at or above 50 ms were 488/31,506 for C6, 1,260/39,040 for D2-off and 330/32,078 for D2-on after warmup and movie exclusions. These pooled observations cannot establish causal speed differences. |
| Route and stability | Four shared movie-end landmark mismatches broke deterministic controller replay. The two-hour active enabled run and one-hour matched disabled control were incomplete. Default enablement and full-game coverage remain unqualified. |
| MPEG-2 | The affected movie span appeared with C6 and D2-off and also in the D2-on statistics session. Movie-overlapping windows were excluded from the descriptive comparison. Root cause remains open. |

The deterministic suite compares more than final state. For queued work it checks packet order, timing, visibility, and directed memory and pipeline checkpoints. Captured replay and headless pressure fixtures cover bounded scenarios. They leave long-duration and broader live-scheduler behavior open.
