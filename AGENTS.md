# Notes for coding agents

Python tools for the Kurzweil PC88 keyboard's Setup SysEx format and front-panel control.
See README.md for what each file does.

## Keep the README file tree current

README.md has a file tree under "What's here", with a one-line description of every tracked file
and directory. **In the same change that adds, removes, renames or repurposes a tracked file, update
that tree.** Check it against `git ls-files` before committing. Generated files under `examples/syx/`
can be described as a group, not one by one.

## Conventions

- **Naming:** "SysEx" is fine in prose. Don't use lowercase `sysex` in identifiers or file names
  (use names like `pc88messages.py` and `split_messages()`). The `.syx` extension is fine.
- **No dependencies** beyond the Python 3.10+ standard library. Live use shells out to ALSA's `amidi`.
- **Tests:** run `python3 -m unittest discover -p "test_*.py"` before committing. Tests that need real dumps
  (in `~/.local/share/pc88/dumps/`) must skip cleanly when the dumps are absent.
- **Format claims:** FORMAT.md marks each field *confirmed* or *guess*. Only promote a field to
  confirmed with evidence (a diff of real dumps, or a write and read-back on the keyboard), and say
  what the evidence was.
- **Copyright:** the transcribed manual (`manual/*.md`, `manual/parts/`) and the PDF are gitignored.
  Never commit them. The scripts in `manual/` are fine.
- **Commit identity:** `Victor Biederbeck <james@jamesbiederbeck.com>`, not the machine's global identity.

## Working with the real keyboard

Read UI-STATES.md before scripting button presses, and generate sequences with `pc88panel.navigate()` (or
`pc88panel.py go`), which always starts from an anchor and never trusts a current state, instead of
hand-writing them. To press buttons *at* a state, use `pc88panel.perform(state, buttons)` (or
`pc88panel.py do STATE BUTTON...`): every action declares the state it's meant for, is simulated
against the model before anything is sent, and ends on an anchor. When a press isn't modelled, extend
`_press_effect` (with a test) instead of bypassing the check. Don't send `plan(..., current=...)` / `plan --from` sequences to the keyboard; keep `MENUS` in pc88panel.py in step with UI-STATES.md. Store > Delete has no confirmation and sits one
`>>>` after Dump, and Global > Reset erases everything after two Enters. Start every press sequence
from an anchor (Internal Voices or MIDI Setups) and end on one. Never send Store/Delete/Reset
sequences, or `send` to a slot, without the user's explicit go-ahead naming the slot.
