"""Run from the port checkout with python3 -m unittest discover -s tests.

Synthetic checks for tools/vu1gen.py: VBL1 record validation and the emitted block shape. Every record here is
built by the test from made-up instruction words; no game data is involved."""

import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
os.environ.setdefault("PS2RECOMP", str(Path(tempfile.gettempdir()) / "vu1gen-test-no-runner"))
sys.path.insert(0, str(TOOLS))
import vu1gen  # noqa: E402

UPPER_NOP = 0x000002FF
LOWER_NOP = 0x8000033C
# ADD.xyzw vf1, vf2, vf3 (writes MAC/status), plain upper-only pair
UPPER_ADD = (0xF << 21) | (3 << 16) | (2 << 11) | (1 << 6) | 0x28


def key_for(start, pairs):
    """The runtime's FNV-1a key: start/count, then all instruction words, then all classification bytes."""
    payload = (struct.pack("<II", start, len(pairs))
               + b"".join(struct.pack("<II", lo, up) for lo, up, _ in pairs)
               + bytes(plain for _, _, plain in pairs))
    h = 1469598103934665603
    for byte in payload:
        h = ((h ^ byte) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def record(start, pairs, key=None, magic=b"VBL1"):
    key = key_for(start, pairs) if key is None else key
    data = magic + struct.pack("<QII", key, start, len(pairs))
    for lower, upper, plain in pairs:
        data += struct.pack("<IIB", lower, upper, plain)
    return data


PAIRS = [(LOWER_NOP, UPPER_ADD, 2), (LOWER_NOP, UPPER_ADD, 2), (LOWER_NOP, UPPER_NOP, 2),
         (LOWER_NOP, UPPER_NOP, 2), (LOWER_NOP, UPPER_NOP, 2), (LOWER_NOP, UPPER_NOP, 0)]


class Vu1GenTests(unittest.TestCase):
    def read(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "blocks.vbl"
            path.write_bytes(data)
            return vu1gen.read_logs([path])

    def test_valid_records_and_duplicates(self):
        blocks = self.read(record(16, PAIRS) + record(16, PAIRS))
        self.assertEqual(blocks, {key_for(16, PAIRS): (16, PAIRS)})

    def test_rejects_bad_magic(self):
        with self.assertRaisesRegex(SystemExit, "bad VBL magic"):
            self.read(record(16, PAIRS, magic=b"VBL2"))

    def test_rejects_truncated_header_and_pairs(self):
        with self.assertRaisesRegex(SystemExit, "truncated VBL header"):
            self.read(record(16, PAIRS) + b"VBL1")
        with self.assertRaisesRegex(SystemExit, "truncated VBL pairs"):
            self.read(record(16, PAIRS)[:-3])

    def test_rejects_invalid_pair_range(self):
        with self.assertRaisesRegex(SystemExit, "invalid VBL pair range"):
            self.read(record(2047, PAIRS))

    def test_rejects_key_mismatch(self):
        with self.assertRaisesRegex(SystemExit, "VBL key mismatch"):
            self.read(record(16, PAIRS, key=key_for(16, PAIRS) ^ 1))

    def test_emitted_block_keeps_every_flag_entry(self):
        # Two status-writing FMACs: the old in-block rule would have dropped the first entry; bounded returns can
        # observe the pending ring, so every issued entry is kept.
        self.assertEqual(vu1gen.dead_flag_pairs(PAIRS), set())
        text = vu1gen.emit_block(key_for(16, PAIRS), 16, PAIRS)
        self.assertNotIn(", true>", text)
        self.assertIn(f"F::upperC<0x{UPPER_ADD:08x}u>(vu); F::plainEnd(vu);", text)
        # pairs after the first end with the compile-time vf0/vi0 restore decision
        self.assertIn(f"F::plainEndC<0x{UPPER_ADD:08x}u, 0x{LOWER_NOP:08x}u>(vu);", text)
        self.assertIn("ended = F::finishPairC<", text)


if __name__ == "__main__":
    unittest.main()
