# PC88 front panel as a state machine

For sending button System Exclusive messages from a computer safely (`buttons.json`). Built from the
manual (chapter/page in brackets). States marked **?** are not in the manual and haven't been tested.

Legend: 🟢 safe · 🟡 changes the edit buffer or a Global setting (undo by hand) · 🔴 destroys stored data

## 1. Modes and menus

Every **Zone Parameter** button (MIDI Transmit … Store) jumps to the *first item* of its menu, even if
you are already in it [5-1]. **Internal Voices** and **MIDI Setups** leave any menu [1-4]. These are
the only reliable "known state" anchors.

```mermaid
stateDiagram-v2
    [*] --> InternalVoices : power on
    InternalVoices --> SetupSelect : MIDI Setups 🟢
    SetupSelect --> SetupPlay : Sound/Setup Select 1-16, or keypad + Enter 🟢
    SetupPlay --> SetupSelect : MIDI Setups 🟢

    state "Any menu" as Menus {
        ZoneParamMenu : MIDI Transmit / Program / Key Range /\nTranspose / Velocity / Controllers
        ArpMenu : Arpeggiator
        EffectsMenu : Effects
        MidiReceive : MIDI Receive (temporary single-channel mode)
        GlobalMenu : Global (see 3)
        StoreMenu : Store (see 2)
        CopyMenu : Copy (see 4)
    }

    InternalVoices --> Menus : any Zone Parameter button 🟢
    SetupPlay --> Menus : any Zone Parameter button 🟢
    Menus --> Menus : another Zone Parameter button = its first item 🟢
    Menus --> InternalVoices : Internal Voices 🟢 (escape)
    Menus --> SetupSelect : MIDI Setups 🟢 (escape)

    note right of Menus
        Inside a menu:  <<< / >>> move between items 🟢
        Alpha wheel, + / −, keypad digits change the shown value at once 🟡
        Setup edits stay in the edit buffer until Store; Global values apply directly
    end note
```

## 2. Store menu: the most dangerous path

`Store` opens on item 1. Each `>>>` moves one item. **Enter executes the shown item immediately.**
`<<<` or any Parameter button bails out [5-18 to 5-20].

```mermaid
stateDiagram-v2
    direction LR
    [*] --> Replace : Store
    Replace : 1 "Replace/Save setup N?"
    Rename : 2 "Rename setup…?"
    Dump : 3 "Dump setup…?"
    Delete : 4 "Delete setup…?"
    Replace --> Rename : >>>
    Rename --> Dump : >>>
    Dump --> Delete : >>>
    Delete --> Dump : <<<
    Dump --> Rename : <<<
    Rename --> Replace : <<<
    Replace --> Stored : Enter 🔴 overwrites slot N with the edit buffer
    Rename --> Naming : Enter 🟢 (name editor)
    Dump --> Dumped : Enter 🟢 sends the Setup out MIDI
    Delete --> Deleted : Enter 🔴 NO confirmation (user slot erased; factory slot reverts)
    Delete --> [*] : <<< or Parameter button (bail)
```

**Risk:** the dump path `Store >>> >>> Enter` is **one extra `>>>` away from Delete**. A doubled
press (retransmission, a slow USB-MIDI cable, a script bug) deletes the Setup. A dropped `>>>`
lands on Rename (harmless). Dropping both lands on Replace (overwrites with the current buffer).

## 3. Global menu

Items in order [9-1]. The cursor moves through them, values change with wheel / ± / keypad 🟡, and
Enter triggers the three actions at the end.

```mermaid
stateDiagram-v2
    direction LR
    [*] --> LocalControl : Global
    LocalControl --> Clock : >>>
    Clock --> More : >>> (Transmit Clock … Device ID, Xmit Buttons, Xmit Rvb Sysex, Mem Avail)
    More --> Reset : >>>
    Reset --> DumpAll : >>>
    DumpAll --> MIDIScope : >>>
    Reset : "Reset PC88?"
    DumpAll : "Dump all Setups?"
    MIDIScope : "MIDIScope?"
    Reset --> AreYouSure : Enter 🟡
    AreYouSure --> FactoryReset : Enter 🔴 ALL Setups and settings erased
    AreYouSure --> Reset : Cancel 🟢
    DumpAll --> Sending : Enter 🟢 sends every Setup
    MIDIScope --> Scope : Enter 🟢 (exit: ? press Internal Voices)
```

🟡 Global values that break remote control if changed by a stray wheel turn: **MIDI In** (Merge
filters System Exclusive messages; Remap reroutes notes), **Device ID** (button and dump messages
then need the new ID), **Xmit Buttons**, **Local Control**, **General MIDI** (switches banks).

## 4. Copy menu

`Copy` → "copy Zone N?" (Zone buttons pick another) → `Enter` copies → `>>>` → "paste into Zone M?" →
`Enter` 🟡 overwrites Zone M in the edit buffer (keeps M's MIDI channel) [5-17]. Nothing is stored
until `Store`. Any Parameter button cancels.

## Danger summary

| Action | Path | Confirms? | Level |
|---|---|---|---|
| Factory reset | Global … Reset PC88? → Enter → Enter | yes (2 Enters) | 🔴 |
| Delete a Setup | Store → `>>>` ×3 → Enter | **no** | 🔴 |
| Overwrite a Setup | Store → Enter | no | 🔴 |
| Change a Global value | Global → item → wheel / ± / keypad | no | 🟡 |
| Paste a Zone | Copy → Enter → `>>>` → Enter | no (buffer only) | 🟡 |
| Change a Setup value | any menu → wheel / ± / keypad | no (buffer only) | 🟡 |
| Dump one / all Setups | Store `>>>` `>>>` Enter / Global … Dump all → Enter | no | 🟢 |
| Move, change menu, change mode | cursors, Parameter buttons, IV, MIDI Setups, Cancel | — | 🟢 |

## Rules for scripts

`pc88panel.py` encodes this document as data (`MENUS`) and plans press sequences that follow these
rules: `python3 pc88panel.py plan TARGET [--from STATE] [--then enter] [--return]`. It refuses a
destructive Enter (Replace, Delete, Reset) unless `--allow-destructive` is given.

1. **Start every sequence from an anchor:** Internal Voices or MIDI Setups, then a Parameter button.
   Never assume the current menu position.
2. **Count before Enter.** With Xmit Buttons on, the PC88 echoes every press it acts on. Read the
   echoes back and only send Enter when they match the planned path exactly (e.g. Store, `>>>`, `>>>`).
3. **Pace presses** (≥ 250 ms) and send each press once. Never retry a cursor press blindly.
4. **No wheel / ± / keypad inside Global** unless that value is the goal, and re-check MIDI In = Normal
   and Device ID afterwards.
5. **Never script** Reset, Delete or Store-Replace on a factory or unknown slot without the user's
   explicit go-ahead. Prefer `send` (a System Exclusive write to a named slot) to panel Store.
6. **After a sequence,** go back to an anchor (Internal Voices or MIDI Setups) so a later press can't
   land on a stale menu item.
7. Open question **?**: does the cursor wrap from the first item to the last? Until tested, never press
   `<<<` on a menu's first item in Global or Store.
