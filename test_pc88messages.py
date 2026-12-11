import unittest
from pathlib import Path

import pc88messages as P

DUMP = Path.home() / ".local/share/pc88/dumps/pc88-setups-20261209-214921.syx"


@unittest.skipUnless(DUMP.exists(), "real dump not present")
class RealDump(unittest.TestCase):
    def setUp(self):
        self.raw = P.split_messages(DUMP.read_bytes())
        self.msgs = [P.SetupMessage.from_bytes(m) for m in self.raw]

    def test_count_and_ids(self):
        self.assertEqual(len(self.msgs), 66)
        self.assertEqual([m.object_id for m in self.msgs], list(range(1, 65)) + [127, 128])

    def test_roundtrip_exact(self):
        for raw, m in zip(self.raw, self.msgs):
            self.assertFalse(m.edited)
            self.assertEqual(m.to_bytes(), raw, m.name)

    def test_known_fields(self):
        s = next(m for m in self.msgs if m.object_id == 4)
        self.assertEqual(s.name, "Dynamic 5ths")
        z1, z2, z3, _ = s.setup.zones
        self.assertEqual((z1.channel, z1.program, z1.key_range, z1.transpose), (1, 18, (21, 127), 7))
        self.assertEqual((z2.channel, z2.program, z2.key_range), (2, 3, (0, 108)))
        self.assertIsNone(z3.channel)

    def test_edit_gets_valid_checksum(self):
        m = self.msgs[0]
        m.setup.zones[0].program = 5
        self.assertTrue(m.edited)
        out = m.to_bytes()                     # from_bytes verifies the checksum
        self.assertEqual(P.SetupMessage.from_bytes(out).setup.zones[0].program, 5)

    def test_bad_checksum_rejected(self):
        bad = bytearray(self.raw[0])
        bad[-2] ^= 1
        with self.assertRaises(P.FormatError):
            P.SetupMessage.from_bytes(bytes(bad))


SESSION = Path.home() / ".local/share/pc88/dumps/session-20261210-1610.syx"


@unittest.skipUnless(SESSION.exists(), "transpose session dump not present")
class TransposeEdit(unittest.TestCase):
    def test_matches_pc88_own_dump(self):
        """Editing transpose 0 -> 1 in Python reproduces the PC88's own dump of that edit."""
        msgs = [P.SetupMessage.from_bytes(m) for m in P.split_messages(SESSION.read_bytes()) if m[3] == 0x78]
        raws = [m for m in P.split_messages(SESSION.read_bytes()) if m[3] == 0x78]
        s65 = [(m, r) for m, r in zip(msgs, raws) if m.object_id == 65]
        base = next(m for m, _ in s65 if m.setup.zones[0].transpose == 0)
        real = next(r for m, r in s65 if m.setup.zones[0].transpose == 1)
        base.setup.zones[0].transpose = 1
        self.assertEqual(base.to_bytes(), real)


class Fields(unittest.TestCase):
    def test_setters(self):
        z = P.Zone(0, bytearray(P.ZONE_SIZE))
        z.channel, z.program, z.key_range, z.transpose = 16, 127, (21, 108), -24
        self.assertEqual((z.channel, z.program, z.key_range, z.transpose), (16, 127, (21, 108), -24))
        z.channel = None
        self.assertFalse(z.enabled)
        with self.assertRaises(ValueError):
            z.channel = 17
        with self.assertRaises(ValueError):
            z.key_range = (60, 10)

    def test_rejects_foreign(self):
        with self.assertRaises(P.FormatError):
            P.SetupMessage.from_bytes(bytes([0xF0, 0x43, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0xF7]))


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(DUMP.exists(), "real dump not present")
class Cli(unittest.TestCase):
    def test_set_and_extract(self):
        import tempfile, contextlib, io
        import pc88setups as C
        with tempfile.TemporaryDirectory() as td:
            out = f"{td}/edit.syx"
            with contextlib.redirect_stdout(io.StringIO()):
                C.main(["set", str(DUMP), "1", "--zone", "2", "--program", "40", "--keys", "21-59",
                        "--transpose", "-12", "--name", "Edited", "--to-slot", "66", "-o", out])
            (m,) = C.setup_messages(out)
            self.assertEqual((m.object_id, m.name), (66, "Edited"))
            z = m.setup.zones[1]
            self.assertEqual((z.program, z.key_range, z.transpose), (40, (21, 59), -12))
            ex = f"{td}/one.syx"
            with contextlib.redirect_stdout(io.StringIO()):
                C.main(["extract", str(DUMP), "4", "-o", ex])
            orig = next(r for r in P.split_messages(DUMP.read_bytes()) if r[7] * 128 + r[8] == 4)
            self.assertEqual(open(ex, "rb").read(), orig)
