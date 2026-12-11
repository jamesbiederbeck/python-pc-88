"""Dataclasses for Kurzweil PC88 Setup SysEx ("Dump all Setups"), reverse-engineered.

See FORMAT.md for what is confirmed and what is a guess. Summary:

    F0 07 <dev> 78 09 | type(2x7bit)=119 | id(2x7bit) | size(3x7bit) | mode | name NUL | stream | F7

`stream` is a bit stream: a leading 0 pad bit, then `size` data bytes MSB-first, zero fill to
ceil(8*size/7)+1 groups, packed 7 bits per MIDI byte; then 1 checksum byte = (sum(packed) - 1) & 0x7F.
Data = 4 zones x 226 bytes + a tail of Setup-wide settings.

Parsing and re-serialising reproduces captured messages byte for byte; edited Setups get a
correct checksum.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

KURZWEIL = 0x07
PRODUCT_K2000_FAMILY = 0x78
CMD_WRITE = 0x09
TYPE_SETUP = 119
ZONE_SIZE = 226
NUM_ZONES = 4

# Zone field offsets (see FORMAT.md). Only these are confirmed.
OFF_CHANNEL = 2       # 1-16, 0 = Off
OFF_PROGRAM = 4       # 0-127
OFF_KEY_LO = 13       # MIDI note
OFF_KEY_HI = 14       # MIDI note
OFF_TRANSPOSE = 15    # signed 16-bit big-endian, semitones


class FormatError(ValueError):
    pass


def _seven(b: bytes) -> int:
    """Big-endian number from 7-bit MIDI data bytes."""
    v = 0
    for x in b:
        v = v * 128 + x
    return v


def _to_seven(v: int, n: int) -> bytes:
    out = []
    for _ in range(n):
        out.append(v & 0x7F)
        v >>= 7
    if v:
        raise FormatError("value too large for field")
    return bytes(reversed(out))


@dataclass
class Zone:
    """One of a Setup's four 226-byte zone blocks. Unmapped bytes are kept in `raw`."""
    index: int                      # 0-3
    raw: bytearray

    @property
    def channel(self) -> int | None:
        """MIDI channel 1-16, or None for Off."""
        return self.raw[OFF_CHANNEL] or None

    @channel.setter
    def channel(self, ch: int | None) -> None:
        if ch is not None and not 1 <= ch <= 16:
            raise ValueError("channel must be 1-16 or None (Off)")
        self.raw[OFF_CHANNEL] = ch or 0

    @property
    def program(self) -> int:
        return self.raw[OFF_PROGRAM]

    @program.setter
    def program(self, p: int) -> None:
        if not 0 <= p <= 127:
            raise ValueError("program must be 0-127")
        self.raw[OFF_PROGRAM] = p

    @property
    def key_range(self) -> tuple[int, int]:
        return self.raw[OFF_KEY_LO], self.raw[OFF_KEY_HI]

    @key_range.setter
    def key_range(self, r: tuple[int, int]) -> None:
        lo, hi = r
        if not 0 <= lo <= hi <= 127:
            raise ValueError("key range must satisfy 0 <= lo <= hi <= 127")
        self.raw[OFF_KEY_LO], self.raw[OFF_KEY_HI] = lo, hi

    @property
    def transpose(self) -> int:
        return int.from_bytes(self.raw[OFF_TRANSPOSE:OFF_TRANSPOSE + 2], "big", signed=True)

    @transpose.setter
    def transpose(self, semis: int) -> None:
        self.raw[OFF_TRANSPOSE:OFF_TRANSPOSE + 2] = semis.to_bytes(2, "big", signed=True)

    @property
    def enabled(self) -> bool:
        return self.channel is not None

    def __repr__(self) -> str:
        ch = self.channel or "Off"
        lo, hi = self.key_range
        return f"Zone({self.index + 1}: ch={ch} prog={self.program} keys={lo}-{hi} tr={self.transpose:+d})"


@dataclass
class Setup:
    """Decoded Setup data: four zones plus an undecoded tail of Setup-wide settings."""
    zones: list[Zone]
    tail: bytearray

    @classmethod
    def from_data(cls, data: bytes) -> Setup:
        if len(data) < NUM_ZONES * ZONE_SIZE:
            raise FormatError(f"setup data too short: {len(data)} bytes")
        zones = [Zone(i, bytearray(data[i * ZONE_SIZE:(i + 1) * ZONE_SIZE])) for i in range(NUM_ZONES)]
        return cls(zones, bytearray(data[NUM_ZONES * ZONE_SIZE:]))

    def to_data(self) -> bytes:
        return b"".join(bytes(z.raw) for z in self.zones) + bytes(self.tail)


@dataclass
class SetupMessage:
    """One SysEx WRITE message carrying a Setup."""
    device_id: int
    object_id: int                  # 1-64 Setups, 127 Default, 128 Clear (as seen)
    name: str
    setup: Setup
    mode: int = 0
    object_type: int = TYPE_SETUP
    extra_bits: str = ""            # stream bits between the data and the checksum (meaning unknown; kept)
    _original_data: bytes = field(default=b"", repr=False)

    # ---- parsing -------------------------------------------------------------------------
    @classmethod
    def from_bytes(cls, msg: bytes) -> SetupMessage:
        if len(msg) < 16 or msg[0] != 0xF0 or msg[-1] != 0xF7:
            raise FormatError("not a complete SysEx message")
        if msg[1] != KURZWEIL or msg[3] != PRODUCT_K2000_FAMILY or msg[4] != CMD_WRITE:
            raise FormatError("not a Kurzweil K2000-family WRITE message")
        obj_type = _seven(msg[5:7])
        if obj_type != TYPE_SETUP:
            raise FormatError(f"object type {obj_type} is not a Setup ({TYPE_SETUP})")
        size = _seven(msg[9:12])
        try:
            nend = msg.index(0, 13)
        except ValueError:
            raise FormatError("name is not NUL-terminated") from None
        packed, ck = msg[nend + 1:-2], msg[-2]
        if checksum(packed) != ck:
            raise FormatError(f"bad checksum: got {ck:#04x}, computed {checksum(packed):#04x}")
        stream = "0" + "".join(format(b, "07b") for b in packed)
        if len(stream) < size * 8:
            raise FormatError("stream shorter than the declared size")
        data = bytes(int(stream[i:i + 8], 2) for i in range(0, size * 8, 8))
        return cls(device_id=msg[2], object_id=_seven(msg[7:9]), name=msg[13:nend].decode("latin-1"),
                   setup=Setup.from_data(data), mode=msg[12], object_type=obj_type,
                   extra_bits=stream[size * 8:], _original_data=data)

    # ---- serialising ---------------------------------------------------------------------
    @property
    def edited(self) -> bool:
        return self.setup.to_data() != self._original_data

    def to_bytes(self, allow_unverified: bool = False) -> bytes:
        """Encode, computing the padding and checksum (solved 2026-12-10, see FORMAT.md).
        Unedited messages come back byte for byte. `allow_unverified` is kept for compatibility
        and is no longer needed."""
        data = self.setup.to_data()
        name = self.name.encode("latin-1")
        if 0 in name:
            raise FormatError("name contains NUL")
        packed = pack_stream(data, self.extra_bits)
        return (bytes([0xF0, KURZWEIL, self.device_id & 0x7F, PRODUCT_K2000_FAMILY, CMD_WRITE])
                + _to_seven(self.object_type, 2) + _to_seven(self.object_id, 2)
                + _to_seven(len(data), 3) + bytes([self.mode]) + name + b"\0"
                + packed + bytes([checksum(packed)]) + b"\xF7")


def pack_stream(data: bytes, trailer: str = "") -> bytes:
    """The data MSB-first without its first bit (always 0), then `trailer` bits (what followed the
    data in the captured message; meaning unknown), or zero fill to ceil(8n/7) + 1 groups when there
    is none. Decoding is the mirror image: prepend a 0 bit to the unpacked bits."""
    if data and data[0] & 0x80:
        raise FormatError("first data byte must be < 0x80 (its top bit is not transmitted)")
    bits = "".join(format(b, "08b") for b in data)[1:]
    if trailer:
        bits += trailer
    else:
        bits = bits.ljust((-(-len(data) * 8 // 7) + 1) * 7, "0")
    if len(bits) % 7:
        raise FormatError("data + trailer do not fill whole 7-bit groups")
    return bytes(int(bits[i:i + 7], 2) for i in range(0, len(bits), 7))


def checksum(packed: bytes) -> int:
    """(sum of the packed data bytes - 1) & 0x7F. Fits all 136 captured Setup messages."""
    return (sum(packed) - 1) & 0x7F


# ---- files -------------------------------------------------------------------------------
def split_messages(raw: bytes) -> list[bytes]:
    """Complete F0..F7 messages in a byte stream; other bytes are dropped."""
    out, cur = [], None
    for b in raw:
        if b == 0xF0:
            cur = bytearray([b])
        elif cur is not None:
            cur.append(b)
            if b == 0xF7:
                out.append(bytes(cur))
                cur = None
    return out


def load(path: str | Path) -> list[SetupMessage]:
    return [SetupMessage.from_bytes(m) for m in split_messages(Path(path).read_bytes())]


def save(messages: list[SetupMessage], path: str | Path, allow_unverified: bool = False) -> None:
    Path(path).write_bytes(b"".join(m.to_bytes(allow_unverified) for m in messages))
