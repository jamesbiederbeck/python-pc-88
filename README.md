# python-pc-88

Read, edit and write **Kurzweil PC88** Setups over MIDI SysEx, and drive its front panel from a
computer. The PC88's SysEx format isn't documented in its manual. This repo has a reverse-engineered
description and a working implementation.

Tested on one PC88 (with the VGM board) over a USB-MIDI cable on Linux. A Setup generated in Python was
written to the keyboard and read back byte-identical.

## What's here

```
python-pc-88/
├── .gitignore              keeps the copyrighted manual text, caches and agent worktrees out of git
├── README.md               this file
├── AGENTS.md               instructions for coding agents working on this repo
├── FORMAT.md               the Setup SysEx format: confirmed fields vs guesses, open questions
├── UI-STATES.md            front-panel state machine: which button presses are safe, which destroy data
├── pc88messages.py         library: Zone / Setup / SetupMessage dataclasses; decode, edit, re-encode
│                           (7-bit packing, trailer bits and checksum included)
├── pc88setups.py           CLI: list, show, verify, set, extract on .syx files; read and send on a live PC88
├── pc88panel.py            front-panel state machine (menus, items, what Enter does) and a planner that
│                           emits safe button sequences; navigate() always starts from an anchor,
│                           perform() runs checked button actions at a declared state;
│                           CLI: states, go, do (keyboard-safe), plan (offline) [--send]
├── test_pc88messages.py    tests for the Setup format and pc88setups (real-dump tests skip when absent)
├── test_pc88panel.py       tests for the panel model and planner
├── buttons.json            SysEx IDs for all 61 front-panel buttons and the Alpha wheel (the PC88 obeys them)
├── examples/
│   ├── make_examples.py    builds example Setups from a template dump (decoded fields only)
│   └── syx/                ten generated Setups for slots 66-75, all-examples.syx, and a README
│                           describing each one and what to finish on the panel
└── manual/                 tools used to transcribe the manual to Markdown and check coverage
    ├── assemble.py         joins the transcribed parts into one document
    ├── coverage.py         word coverage of the transcription against the PDF text, per page
    └── coverage_pages.py   stricter per-page check against each page's own section
                            (the transcription itself isn't included: the manual is copyrighted)
```

## Usage

Needs Python 3.10+ and, for live use, ALSA's `amidi`. No other dependencies.

```bash
python3 pc88setups.py list dump.syx                 # Global > "Dump all Setups" captured to a file
python3 pc88setups.py show dump.syx 1
python3 pc88setups.py set dump.syx 65 --zone 2 --channel 2 --program 17 --keys 21-59 -o split.syx
python3 pc88setups.py --port hw:2,0,0 send split.syx    # writes Setup 65 on the keyboard (asks first)
python3 pc88setups.py --port hw:2,0,0 read 65 -o back.syx
python3 pc88panel.py go store.dump --setup 65 --then enter   # safe presses: anchor, select 65, dump, anchor
python3 pc88panel.py do velocity.offset wheel:3              # an action at a declared state, checked first
python3 -m unittest discover -p "test_*.py"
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
