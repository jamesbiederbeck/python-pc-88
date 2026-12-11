# python-pc-88

Read, edit and write **Kurzweil PC88** Setups over MIDI SysEx, and drive its front panel from a
computer. The PC88's SysEx format isn't documented in its manual. This repo has a reverse-engineered
description and a working implementation.

Tested on one PC88 (with the VGM board) over a USB-MIDI cable on Linux. A Setup generated in Python was
written to the keyboard and read back byte-identical.

## What's here

| File | What |
|---|---|
| `pc88messages.py` | Dataclasses for Setup messages: decode, edit, re-encode (padding and checksum included) |
| `pc88setups.py` | CLI: `list`, `show`, `verify`, `set`, `extract` on `.syx` files; `read` and `send` to a live PC88 |
| `FORMAT.md` | The Setup SysEx format: what's confirmed, what's still a guess |
| `buttons.json` | SysEx IDs for all 61 front-panel buttons and the Alpha wheel. The PC88 obeys them |
| `test_pc88messages.py` | Tests. The ones that use real dumps skip if no dump is present |
| `manual/` | Tools used to transcribe the manual to Markdown and check coverage. The transcription itself isn't included, since the manual is copyrighted |

## Usage

Needs Python 3.10+ and, for live use, ALSA's `amidi`. No other dependencies.

```bash
python3 pc88setups.py list dump.syx                 # Global > "Dump all Setups" captured to a file
python3 pc88setups.py show dump.syx 1
python3 pc88setups.py set dump.syx 65 --zone 2 --channel 2 --program 17 --keys 21-59 -o split.syx
python3 pc88setups.py --port hw:2,0,0 send split.syx    # writes Setup 65 on the keyboard (asks first)
python3 pc88setups.py --port hw:2,0,0 read 65 -o back.syx
python3 -m unittest test_pc88messages
```

`read` and `send` need the PC88's **Global > MIDI In = Normal**, because Merge filters SysEx.
`read` selects the Setup and starts the dump by sending button SysEx, so nothing has to be pressed by hand.

## Format in one paragraph

`F0 07 <device> 78 09`, then object type 119 (Setup), the slot number, a 3-byte size, a mode byte, the
NUL-terminated name, the data packed 7 bits per MIDI byte (the first data bit, always 0, isn't sent),
any trailer bits, and a checksum byte = (sum of packed bytes − 1) & 0x7F, then `F7`. The data is 4 zones
of 226 bytes plus Setup-wide settings. Decoded zone fields: MIDI channel, program, key range, transpose.
Details and open questions: [FORMAT.md](FORMAT.md).

Buttons: `F0 07 <device> 30 01 02 08 <01 press | 02 release | 04 wheel> 00 00 00 <id> F7`.

Not affiliated with Kurzweil or Young Chang.
