#!/usr/bin/env python3
"""pc88panel: the PC88 front panel as a state machine, and a planner for safe button sequences.

The model follows UI-STATES.md (built from the manual). A state is a mode or a (menu, item) pair.
Every Zone Parameter button jumps to its menu's entry item; Internal Voices and MIDI Setups leave any
menu. The planner only relies on those documented anchors and on `<<<` / `>>>` moving one item, never
on cursor wrap-around (untested), and it refuses to end on a destructive Enter unless told to.

    python3 pc88panel.py states                         # menus, items and what Enter does at each
    python3 pc88panel.py plan store.dump                # presses to reach Store > Dump
    python3 pc88panel.py plan setup:65                  # select Setup 65
    python3 pc88panel.py plan store.dump --then enter --return   # dump, then go back to an anchor
    python3 pc88panel.py plan store.rename --from store.dump      # relative move from a known state
    python3 pc88panel.py --port hw:2,0,0 plan setup:65 --send     # actually press the buttons

Targets/states: `internal_voices`, `setups`, `setup:N`, `MENU` or `MENU.ITEM` (see `states`), and
`unknown` (only as --from).
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field

# ---- buttons (IDs from buttons.json) ---------------------------------------------------------
BUTTONS: dict[str, int] = {
    "iv": 0x51, "setups": 0x52, "prev": 0x53, "next": 0x54,
    **{f"s{n}": n for n in range(1, 17)},
    "k0": 0x15, **{f"k{n}": 0x15 + n for n in range(1, 10)},
    "sign": 0x20, "enter": 0x21, "cancel": 0x22,
    "reverb": 0x29, "reverb_tone": 0x2C, "chorus": 0x2F,
    "midi_transmit": 0x33, "program": 0x34, "key_range": 0x35, "transpose": 0x36, "velocity": 0x37,
    "controllers": 0x38, "arpeggiator": 0x39, "effects": 0x3A, "midi_receive": 0x3B, "global": 0x3C,
    "copy": 0x3D, "store": 0x3E,
    "zone1": 0x42, "zone2": 0x43, "zone3": 0x44, "zone4": 0x45,
    "solo": 0x4A, "e": 0x4B, "f": 0x4C, "g": 0x4D,
    "plus": 0x55, "minus": 0x56, "right": 0x57, "left": 0x58, "panic": 0x59,
}

# ---- what Enter does ------------------------------------------------------------------------
SAFE, BUFFER, GLOBAL, DESTRUCTIVE = "safe", "buffer", "global", "destructive"


@dataclass(frozen=True)
class Item:
    name: str
    enter: str = BUFFER          # effect class of pressing Enter on this item
    note: str = ""


@dataclass(frozen=True)
class Menu:
    button: str                  # the Zone Parameter button that opens it
    items: tuple[Item, ...]
    entry: int = 0               # item the button lands on (Program opens on the voice, Bank is left of it)
    navigable: bool = True       # False: item positions not modelled, only the entry is reachable
    verified: bool = False       # item order confirmed on the keyboard (else: from the manual only)


def _items(names, enter=BUFFER):
    return tuple(Item(n, enter) for n in names)


MENUS: dict[str, Menu] = {
    "midi_transmit": Menu("midi_transmit", _items(["channel", "destination", "bend_semitones", "bend_cents"])),
    "program": Menu("program", _items(["bank", "program", "entry_transmit", "bank_mode",
                                       "prog_num_display", "prog_name_display"]), entry=1),
    "key_range": Menu("key_range", _items(["low", "high", "note_map"])),
    "transpose": Menu("transpose", _items(["transposition"])),
    "velocity": Menu("velocity", _items(["scale", "offset", "curve", "min", "max"])),
    "controllers": Menu("controllers", _items(["wheel1_up"]), navigable=False),
    "arpeggiator": Menu("arpeggiator", _items(["active"]), navigable=False),
    "effects": Menu("effects", _items(["algorithm"]), navigable=False),
    "midi_receive": Menu("midi_receive", _items(["channel"]), navigable=False),
    "store": Menu("store", (
        Item("replace", DESTRUCTIVE, "overwrites the slot with the edit buffer"),
        Item("rename", SAFE, "opens the name editor"),
        Item("dump", SAFE, "sends the Setup out MIDI"),
        Item("delete", DESTRUCTIVE, "erases the Setup, NO confirmation"),
    ), verified=True),
    "global": Menu("global", (*_items(["local_control", "clock", "transmit_clock", "touch", "efx_chg_mode",
                                       "chg_setups", "setup_change_channel", "midi_in", "tuning", "recv_trans",
                                       "bank_sel_ctl", "all_notes_off", "general_midi", "device_id",
                                       "xmit_buttons", "xmit_rvb", "mem_avail"], GLOBAL),
                              Item("reset", DESTRUCTIVE, "asks Are You Sure?; a second Enter erases everything"),
                              Item("dump_all", SAFE, "sends every Setup out MIDI"),
                              Item("midiscope", SAFE, "MIDI monitor on the display"))),
    "copy": Menu("copy", (Item("copy", SAFE, "copies the current Zone"),
                          Item("paste", BUFFER, "overwrites a Zone in the edit buffer"))),
}
ANCHORS = ("iv", "setups")


@dataclass(frozen=True)
class State:
    kind: str                    # unknown | internal_voices | setup_select | setup_play | menu
    menu: str = ""
    item: int = 0
    setup: int = 0

    def __str__(self):
        if self.kind == "menu":
            return f"{self.menu}.{MENUS[self.menu].items[self.item].name}"
        if self.kind == "setup_play":
            return f"setup:{self.setup}"
        return {"internal_voices": "internal_voices", "setup_select": "setups"}.get(self.kind, self.kind)


UNKNOWN = State("unknown")


class UnsafeError(Exception):
    pass


@dataclass
class Step:
    button: str
    after: State
    note: str = ""


@dataclass
class Plan:
    steps: list[Step] = field(default_factory=list)

    @property
    def buttons(self) -> list[str]:
        return [s.button for s in self.steps]

    @property
    def end(self) -> State:
        return self.steps[-1].after if self.steps else UNKNOWN


def parse_state(text: str) -> State:
    t = text.strip().lower()
    if t == "unknown":
        return UNKNOWN
    if t in ("internal_voices", "iv"):
        return State("internal_voices")
    if t in ("setups", "midi_setups"):
        return State("setup_select")
    m = re.fullmatch(r"setup:(\d+)", t)
    if m:
        n = int(m.group(1))
        if not 1 <= n <= 128:
            raise ValueError("Setup number must be 1-128")
        return State("setup_play", setup=n)
    menu, _, item = t.partition(".")
    if menu not in MENUS:
        raise ValueError(f"unknown state/target '{text}' (menus: {', '.join(MENUS)})")
    mm = MENUS[menu]
    if not item:
        return State("menu", menu, mm.entry)
    names = [i.name for i in mm.items]
    if item not in names:
        raise ValueError(f"menu '{menu}' has no item '{item}' (items: {', '.join(names)})")
    idx = names.index(item)
    if not mm.navigable and idx != mm.entry:
        raise ValueError(f"menu '{menu}' item positions aren't modelled; only its entry is reachable")
    return State("menu", menu, idx)


def plan(target: State | str, current: State | str = UNKNOWN, *, then: str | None = None,
         allow_destructive: bool = False, relative: bool = False, return_to: str | None = None) -> Plan:
    """Presses that take the panel from `current` to `target`, optionally `then` pressing Enter.

    Default strategy re-anchors: a mode button when the state is unknown, then the menu's own button
    (always lands on its entry item), then single cursor steps. `relative=True` moves from a known item
    of the same menu instead. Cursors never step outside a menu's item list (wrap is untested).
    """
    target = parse_state(target) if isinstance(target, str) else target
    cur = parse_state(current) if isinstance(current, str) else current
    p = Plan()

    def press(button, state, note=""):
        nonlocal cur
        p.steps.append(Step(button, state, note))
        cur = state

    if target.kind == "unknown":
        raise ValueError("target can't be 'unknown'")
    if target.kind == "internal_voices":
        if cur != target:
            press("iv", target, "anchor: leaves any menu")
    elif target.kind == "setup_select":
        if cur != target:
            press("setups", target, "anchor: leaves any menu")
    elif target.kind == "setup_play":
        if cur != target:
            press("setups", State("setup_select"), "anchor; awaits a Setup number")
            for d in str(target.setup):
                press(f"k{d}", State("setup_select"))
            press("enter", target, f"selects Setup {target.setup}")
    else:  # a menu item
        mm = MENUS[target.menu]
        same_menu = cur.kind == "menu" and cur.menu == target.menu
        if not (relative and same_menu):
            if cur.kind == "unknown":
                press("setups", State("setup_select"), "anchor: known starting point")
            press(mm.button, State("menu", target.menu, mm.entry), "opens the menu on its entry item")
        step = 1 if target.item > cur.item else -1
        while cur.item != target.item:
            nxt = cur.item + step
            if not 0 <= nxt < len(mm.items):
                raise UnsafeError("cursor would leave the menu's item list (wrap-around is untested)")
            press("right" if step > 0 else "left", State("menu", target.menu, nxt))

    if then:
        if then != "enter":
            raise ValueError("only --then enter is supported")
        effect, note = SAFE, ""
        if target.kind == "menu":
            item = MENUS[target.menu].items[target.item]
            effect, note = item.enter, item.note
        elif target.kind in ("internal_voices", "setup_select"):
            effect, note = BUFFER, "Enter outside a menu"
        if effect == DESTRUCTIVE and not allow_destructive:
            raise UnsafeError(f"Enter on {target} is destructive ({note}); pass allow_destructive / "
                              "--allow-destructive only with the user's explicit go-ahead")
        press("enter", target, f"Enter: {effect}" + (f" ({note})" if note else ""))
    if return_to:
        if return_to not in ANCHORS:
            raise ValueError(f"return_to must be one of {ANCHORS}")
        press(return_to, State("internal_voices" if return_to == "iv" else "setup_select"),
              "back to an anchor")
    return p


# ---- sending ---------------------------------------------------------------------------------
def button_message(button: str, action: int, device: int = 0) -> bytes:
    """action 1 = press, 2 = release."""
    return bytes([0xF0, 0x07, device & 0x7F, 0x30, 0x01, 0x02, 0x08, action, 0, 0, 0, BUTTONS[button], 0xF7])


def resolve_port(arg: str | None) -> str:
    if arg or os.environ.get("PC88_PORT"):
        return arg or os.environ["PC88_PORT"]
    out = subprocess.run(["amidi", "-l"], capture_output=True, text=True).stdout
    ports = re.findall(r"^\S+\s+(hw:\S+)\s+(.*)$", out, re.M)
    if len(ports) != 1:
        sys.exit(f"pass --port (found {len(ports)} MIDI ports: {ports})")
    return ports[0][0]


def send_presses(port: str, buttons: list[str], device: int = 0, gap: float = 0.25) -> None:
    """Press and release each button once, `gap` seconds apart (no retries: see UI-STATES.md)."""
    for b in buttons:
        for action in (1, 2):
            subprocess.run(["amidi", "-p", port, "-S", button_message(b, action, device).hex()], check=True)
            time.sleep(0.05)
        time.sleep(gap)


# ---- CLI -------------------------------------------------------------------------------------
def cmd_states(a):
    print("modes: internal_voices, setups, setup:N   (anchors: iv, setups)")
    for name, m in MENUS.items():
        tag = "verified" if m.verified else "from manual"
        print(f"\n{name}  (button {m.button}; {tag}{'' if m.navigable else '; entry only'})")
        for i, it in enumerate(m.items):
            mark = "->" if i == m.entry else "  "
            print(f"  {mark} {i:2d} {it.name:<22} Enter: {it.enter}{'  ' + it.note if it.note else ''}")


def cmd_plan(a):
    try:
        p = plan(a.target, a.current, then=a.then, allow_destructive=a.allow_destructive,
                 relative=a.relative, return_to=a.return_to)
    except (ValueError, UnsafeError) as e:
        sys.exit(f"refused: {e}")
    for s in p.steps:
        print(f"  {s.button:<14} -> {s.after}" + (f"   # {s.note}" if s.note else ""))
    print(f"buttons: {' '.join(p.buttons) or '(none)'}")
    if a.send:
        send_presses(resolve_port(a.port), p.buttons, a.device, a.gap / 1000)
        print(f"sent {len(p.buttons)} presses")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pc88panel", description=__doc__.splitlines()[0])
    ap.add_argument("--port", help="amidi port (or $PC88_PORT)")
    ap.add_argument("--device", type=int, default=0, help="Global > Device ID")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("states", help="list menus, items and Enter effects").set_defaults(fn=cmd_states)
    p = sub.add_parser("plan", help="presses from --from to TARGET")
    p.add_argument("target")
    p.add_argument("--from", dest="current", default="unknown", help="current state if known (default unknown)")
    p.add_argument("--then", choices=["enter"], help="press Enter at the target")
    p.add_argument("--allow-destructive", action="store_true", help="allow Enter on Replace/Delete/Reset")
    p.add_argument("--relative", action="store_true", help="move from --from within the same menu")
    p.add_argument("--return", dest="return_to", choices=list(ANCHORS), nargs="?", const="setups",
                   help="finish on an anchor (default setups)")
    p.add_argument("--send", action="store_true", help="press the buttons on the keyboard")
    p.add_argument("--gap", type=int, default=250, help="ms between presses")
    p.set_defaults(fn=cmd_plan)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
