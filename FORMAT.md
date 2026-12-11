# Kurzweil PC88 Setup SysEx format (reverse-engineered)

Source: one "Dump all Setups" from the user's PC88 (Device ID 0), captured 2026-12-09 through a
CH345 cable: `~/.local/share/pc88/dumps/pc88-setups-20261209-214921.syx`. The manual documents
none of this. Everything below comes from that one capture. **Confirmed** means it is consistent
across all 66 messages and matches the Setup names. **Guess** means it is plausible but unproven.
Decoder: `pc88setups.py`.

## Messages

66 messages: Setups 1-64, then id 127 "Default Setup" and id 128 "A Clear Setup".

| Bytes | Meaning | Status |
|---|---|---|
| `F0 07` | SysEx, Kurzweil | confirmed |
| `00` | Device ID (matches Global > Device ID 0) | guess, needs a dump with another ID |
| `78` | Product ID. Same as Kurzweil's K2000-family SysEx | confirmed constant |
| `09` | Command "WRITE" (K2000-family numbering) | confirmed constant |
| 2 bytes, 7-bit each | Object type = 119 (Setup) | confirmed constant |
| 2 bytes, 7-bit each | Object id: 1-64, 127, 128 | confirmed |
| 3 bytes, 7-bit each | Data size in bytes (948-968) | confirmed (stream length matches) |
| 1 byte | Mode = 0 | constant |
| ASCII + `00` | Setup name, NUL-terminated | confirmed |
| packed bytes | Data bits MSB-first **without the first bit** (always 0; decode by prepending a 0 bit), then trailer bits, packed 7 bits per MIDI byte. Packed length = ceil(8·size/7) + 1 bytes | confirmed: re-encodes all 204 captured messages byte for byte |
| last byte before `F7` | **Checksum** = (sum of the packed data bytes − 1) & 0x7F (from just after the name's NUL to just before this byte) | **confirmed** on 204 messages, and an edit made in Python matches the PC88's own dump of the same edit |
| `F7` | End | |

Trailer: the bits after the data inside the packed bytes. Zero for a Setup stored in a user slot (65), but 1-2 non-zero bytes for many factory Setups. Meaning unknown. Kept verbatim when editing. A factory Setup stored to a user slot came back 8 bytes shorter (948 vs 956), with the first 948 bytes identical.

## Data

4 zone blocks of **226 bytes** each, then a 48-68 byte tail (globals, not decoded).

Zone fields:

| Offset | Field | Status |
|---|---|---|
| 0 | 1 on zone 1, else 0 (2 seen once). Maybe the current or selected zone | guess |
| 2 | MIDI channel: 1-16, 0 = Off | confirmed for factory Setups. Ids 127 and 128 have 0 in every zone, which doesn't fit, so open |
| 3 | 0/1 | unknown |
| 4 | Program number 0-127 | confirmed |
| 8 | 0-3 | unknown (Dest? Bank?) |
| 13 | Key range low (21 = A0 seen) | confirmed |
| 14 | Key range high (108 = C8 seen, 127 default) | confirmed |
| 15-16 | Transpose, signed 16-bit big-endian (+7, +12, -12, -24 seen) | confirmed |
| 17, 18, 21 | mostly 1, 7, 2 | unknown (velocity?) |
| 24+ | 12-byte groups repeated about 13 times, e.g. `64 00 00 00 7f ff ff 01 00 ff ff 00` (min 100? max 127, -1 = none) | probably the per-controller assignments (wheels, sliders, pedals). Unmapped |

## Next steps

- **Map unknown fields:** change one parameter on the PC88 (for example one zone's velocity, or
  wheel 2's controller), dump that single Setup, and diff it against this capture.
- **Device ID:** dump with Device ID 127 to confirm byte 2.
- **Checksum:** solved 2026-12-10 (see table). `pc88messages.py` now encodes edited Setups.

## Button SysEx (Global > Xmit Buttons = On)

`F0 07 <dev> 30 01 02 08 <01 press | 02 release> 00 00 00 <button id> F7`, one message per press
and one per release. IDs seen: `21` = Global, `57` = cursor >>>. Map the rest by pressing each
button once with a recording running.

## Write test (2026-12-10): passed

Slot 65 ("MIDI Template" copy) was edited in Python (zone 1 transpose 2 → 3), sent with
`amidi -s`, then selected and dumped back using button SysEx. The dump that came back is
**byte-identical** to the message sent. So the PC88 accepts generated Setups, and the encoder
(padding, trailer, checksum) is correct end to end. Files: `write-test-65-t3.syx`, `readback-65.syx`
in ~/.local/share/pc88/dumps/.
