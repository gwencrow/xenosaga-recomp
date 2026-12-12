# VU1 microstore digest

[Source](whole_image_digest.inl) · [GPLv3](../../COPYING)

This is the original 67-line digest helper from the December 2026
D1-to-D2 integration. It computes SHA-256 over a caller-supplied VU1
microstore, including bytes outside the instruction ranges a call
actually visits. The initialization values, round constants and
operations come from the SHA-256 specification. [FIPS 180-4](https://csrc.nist.gov/pubs/fips/180-4/upd1/final)

The extract is byte-for-byte from the start of the D2 image include,
through the closing brace of `wholeImageDigest`. It leaves out the
recognition table and dispatch code. The original increment has
SHA-256 `d2f68f9159a35575d7b180a579e917c35e1fce6502098370e5c975b366e50636`.
The [provenance record](../../PROVENANCE.md) identifies its parent
and result trees.

To compile the fragment, include it from a C++20 translation unit
with `<algorithm>`, `<array>`, `<bit>`, `<cstdint>` and the runtime's
`PS2_VU1_CODE_SIZE` constant (16 KiB). Pass a readable buffer of that
size. The return value is eight digest words in SHA-256 order. The
helper computes a digest only. D2's epoch tracking, admission tests
and scheduler handoff are described in the [whole-call notes](../README.md).
