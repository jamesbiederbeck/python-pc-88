#!/usr/bin/env python3
"""pc88setups: read, edit and write Kurzweil PC88 Setups (SysEx), on files or the live keyboard.

Files (any .syx with Setup WRITE messages, e.g. a "Dump all Setups" capture):
    pc88setups.py list  FILE                      one line per Setup
    pc88setups.py show  FILE SLOT                 zones of one Setup (confirmed fields + raw bytes)
    pc88setups.py verify FILE                     check every checksum and exact re-encoding
    pc88setups.py set   FILE SLOT -o OUT [--zone N --channel C|off --program P --keys LO-HI
                         --transpose T] [--name NAME] [--to-slot S]
                                                  edit one Setup, write a new single-message .syx
    pc88setups.py extract FILE SLOT -o OUT        copy one Setup out unchanged

Live PC88 (amidi; port from --port, $PC88_PORT, or the only MIDI port):
    pc88setups.py read SLOT -o OUT                select SLOT and dump it with button SysEx planned by
                                                  pc88panel (ends on the MIDI Setups anchor)
    pc88setups.py send FILE [--yes]               write the Setup(s) in FILE to the PC88

Format notes: FORMAT.md. Only zone channel, program, key range and transpose are decoded;
everything else is kept byte for byte.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pc88messages as P  # noqa: E402
import pc88panel as panel  # noqa: E402


# ---- helpers -----------------------------------------------------------------------------
def setup_messages(path: str) -> list[P.SetupMessage]:
    """Setup WRITE messages in a file; button echoes and other SysEx are skipped."""
    raw = Path(path).read_bytes()
    return [P.SetupMessage.from_bytes(m) for m in P.split_messages(raw)
            if len(m) > 12 and m[1] == P.KURZWEIL and m[3] == P.PRODUCT_K2000_FAMILY and m[4] == P.CMD_WRITE]


def pick(msgs: list[P.SetupMessage], slot: int) -> P.SetupMessage:
    found = [m for m in msgs if m.object_id == slot]
    if not found:
        sys.exit(f"no Setup {slot} in file (have: {', '.join(str(m.object_id) for m in msgs)})")
    return found[-1]   # the latest dump of that slot wins


def zone_summary(z: P.Zone) -> str:
    ch = "Off" if z.channel is None else f"ch{z.channel}"
    lo, hi = z.key_range
    return f"{ch:>4} prog {z.program:3d} keys {lo:3d}-{hi:<3d} transpose {z.transpose:+d}"


def resolve_port(arg: str | None) -> str:
    if arg or os.environ.get("PC88_PORT"):
        return arg or os.environ["PC88_PORT"]
    out = subprocess.run(["amidi", "-l"], capture_output=True, text=True).stdout
    ports = re.findall(r"^\S+\s+(hw:\S+)\s+(.*)$", out, re.M)
    if len(ports) != 1:
        sys.exit(f"pass --port (found {len(ports)} MIDI ports: {ports})")
    return ports[0][0]


def press(port: str, names: list[str], device: int, gap: float = 0.25) -> None:
    panel.send_presses(port, names, device, gap)


# ---- commands ----------------------------------------------------------------------------
def cmd_list(a):
    for m in setup_messages(a.file):
        zones = "  ".join(f"z{i+1}:ch{z.channel}/p{z.program}" for i, z in enumerate(m.setup.zones) if z.channel)
        print(f"{m.object_id:3d}  {m.name:<16} {zones}")


def cmd_show(a):
    m = pick(setup_messages(a.file), a.slot)
    print(f"Setup {m.object_id} {m.name!r}  device {m.device_id}  {len(m.setup.to_data())} data bytes")
    for i, z in enumerate(m.setup.zones):
        print(f"  zone {i+1}: {zone_summary(z)}")
        if a.raw:
            print("    raw", bytes(z.raw).hex(" "))
    if a.raw:
        print("  tail", m.setup.tail.hex(" "))


def cmd_verify(a):
    raws = [r for r in P.split_messages(Path(a.file).read_bytes()) if len(r) > 12 and r[3] == P.PRODUCT_K2000_FAMILY]
    bad = 0
    for r in raws:
        try:
            ok = P.SetupMessage.from_bytes(r).to_bytes() == r
        except P.FormatError as e:
            ok, why = False, str(e)
        else:
            why = "re-encoding differs"
        if not ok:
            bad += 1
            print(f"  BAD slot {r[7]*128+r[8]}: {why}")
    print(f"{len(raws) - bad}/{len(raws)} Setup messages OK")
    sys.exit(1 if bad else 0)


def parse_keys(s: str) -> tuple[int, int]:
    lo, hi = (int(x) for x in s.split("-"))
    return lo, hi


def cmd_set(a):
    m = pick(setup_messages(a.file), a.slot)
    if any(v is not None for v in (a.channel, a.program, a.keys, a.transpose)):
        if not a.zone:
            sys.exit("--zone N is needed for zone fields")
        z = m.setup.zones[a.zone - 1]
        if a.channel is not None:
            z.channel = None if a.channel.lower() == "off" else int(a.channel)
        if a.program is not None:
            z.program = a.program
        if a.keys is not None:
            z.key_range = parse_keys(a.keys)
        if a.transpose is not None:
            z.transpose = a.transpose
    if a.name is not None:
        m.name = a.name
    if a.to_slot is not None:
        m.object_id = a.to_slot
    out = m.to_bytes()
    P.SetupMessage.from_bytes(out)          # re-parse: proves the checksum
    Path(a.out).write_bytes(out)
    print(f"wrote {a.out}: Setup {m.object_id} {m.name!r}")
    for i, z in enumerate(m.setup.zones):
        print(f"  zone {i+1}: {zone_summary(z)}")


def cmd_extract(a):
    m = pick(setup_messages(a.file), a.slot)
    Path(a.out).write_bytes(m.to_bytes())
    print(f"wrote {a.out}: Setup {m.object_id} {m.name!r}")


def cmd_read(a):
    port = resolve_port(a.port)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "cap.syx"
        rec = subprocess.Popen(["amidi", "-p", port, "-r", str(tmp), "-t", str(a.timeout)])
        time.sleep(0.5)
        # One anchored sequence: MIDI Setups, digits, Enter (select), Store >>> >>> Enter (dump), MIDI Setups.
        seq = panel.navigate("store.dump", setup=a.slot, then="enter").buttons
        cut = seq.index("enter") + 1                                   # end of the Setup selection
        press(port, seq[:cut], a.device)
        time.sleep(1.0)                                                # let the Setup load before Store
        press(port, seq[cut:], a.device)
        rec.wait()
        msgs = [m for m in setup_messages(str(tmp)) if m.object_id == a.slot]
        if not msgs:
            sys.exit(f"no dump of Setup {a.slot} arrived (empty slot shows 'Not Found'; check MIDI In = Normal)")
        Path(a.out).write_bytes(msgs[-1].to_bytes())
    print(f"wrote {a.out}: Setup {msgs[-1].object_id} {msgs[-1].name!r}")


def cmd_send(a):
    msgs = setup_messages(a.file)
    if not msgs:
        sys.exit("no Setup messages in file")
    for m in msgs:
        print(f"  Setup {m.object_id} {m.name!r}")
    if not a.yes and input(f"Overwrite {len(msgs)} Setup slot(s) on the PC88? type 'write': ").strip() != "write":
        sys.exit("cancelled")
    port = resolve_port(a.port)
    for m in msgs:
        with tempfile.NamedTemporaryFile(suffix=".syx") as f:
            f.write(m.to_bytes())
            f.flush()
            subprocess.run(["amidi", "-p", port, "-s", f.name], check=True)
        time.sleep(a.interval / 1000)
    print(f"sent {len(msgs)} Setup(s) to {port}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pc88setups", description=__doc__.splitlines()[0])
    ap.add_argument("--port", help="amidi port, e.g. hw:2,0,0 (or $PC88_PORT)")
    ap.add_argument("--device", type=int, default=0, help="PC88 Global > Device ID (default 0)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list"); p.add_argument("file"); p.set_defaults(fn=cmd_list)
    p = sub.add_parser("show"); p.add_argument("file"); p.add_argument("slot", type=int)
    p.add_argument("--raw", action="store_true", help="also print undecoded bytes"); p.set_defaults(fn=cmd_show)
    p = sub.add_parser("verify"); p.add_argument("file"); p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("set"); p.add_argument("file"); p.add_argument("slot", type=int)
    p.add_argument("-o", "--out", required=True); p.add_argument("--zone", type=int, choices=[1, 2, 3, 4])
    p.add_argument("--channel", help="1-16 or off"); p.add_argument("--program", type=int)
    p.add_argument("--keys", help="LO-HI MIDI notes, e.g. 21-108"); p.add_argument("--transpose", type=int)
    p.add_argument("--name"); p.add_argument("--to-slot", type=int); p.set_defaults(fn=cmd_set)
    p = sub.add_parser("extract"); p.add_argument("file"); p.add_argument("slot", type=int)
    p.add_argument("-o", "--out", required=True); p.set_defaults(fn=cmd_extract)
    p = sub.add_parser("read"); p.add_argument("slot", type=int); p.add_argument("-o", "--out", required=True)
    p.add_argument("--timeout", type=float, default=5, help="s of silence before stopping"); p.set_defaults(fn=cmd_read)
    p = sub.add_parser("send"); p.add_argument("file"); p.add_argument("--yes", action="store_true")
    p.add_argument("--interval", type=int, default=200, help="ms between Setups"); p.set_defaults(fn=cmd_send)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
