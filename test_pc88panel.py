import json
import unittest
from pathlib import Path

import pc88panel as Pn


class Buttons(unittest.TestCase):
    def test_ids_match_buttons_json(self):
        mapped = {int(k, 16) for k in json.loads(Path(__file__).with_name("buttons.json").read_text())["confirmed"]}
        self.assertEqual(set(Pn.BUTTONS.values()), mapped)

    def test_message_bytes(self):
        self.assertEqual(Pn.button_message("iv", 1).hex(" "), "f0 07 00 30 01 02 08 01 00 00 00 51 f7")
        self.assertEqual(Pn.button_message("store", 2, device=5)[2], 5)


class Planner(unittest.TestCase):
    def test_store_dump_from_unknown_starts_at_anchor(self):
        p = Pn.plan("store.dump")
        self.assertEqual(p.buttons, ["setups", "store", "right", "right"])
        self.assertEqual(str(p.end), "store.dump")

    def test_read_sequence(self):
        sel = Pn.plan("setup:65")
        self.assertEqual(sel.buttons, ["setups", "k6", "k5", "enter"])
        dump = Pn.plan("store.dump", sel.end, then="enter", return_to="setups")
        self.assertEqual(dump.buttons, ["store", "right", "right", "enter", "setups"])
        self.assertEqual(dump.end.kind, "setup_select")

    def test_destructive_enter_refused(self):
        for target in ("store.delete", "store.replace", "global.reset"):
            with self.assertRaises(Pn.UnsafeError, msg=target):
                Pn.plan(target, then="enter")
        self.assertEqual(Pn.plan("store.delete", then="enter", allow_destructive=True).buttons[-1], "enter")

    def test_navigation_past_delete_without_enter_is_allowed(self):
        self.assertEqual(Pn.plan("store.delete").buttons, ["setups", "store", "right", "right", "right"])

    def test_relative_moves(self):
        self.assertEqual(Pn.plan("store.rename", "store.dump", relative=True).buttons, ["left"])
        self.assertEqual(Pn.plan("store.dump", "store.rename", relative=True).buttons, ["right"])
        # without --relative it re-anchors on the menu button
        self.assertEqual(Pn.plan("store.rename", "store.dump").buttons, ["store", "right"])

    def test_program_bank_is_left_of_entry(self):
        self.assertEqual(Pn.plan("program.bank", "internal_voices").buttons, ["program", "left"])

    def test_global_dump_all(self):
        p = Pn.plan("global.dump_all", "setups", then="enter", return_to="setups")
        self.assertEqual(p.buttons[0], "global")
        self.assertEqual(p.buttons.count("right"), 18)
        self.assertEqual(p.buttons[-2:], ["enter", "setups"])

    def test_no_cursor_outside_menu(self):
        for name, m in Pn.MENUS.items():
            for i in range(len(m.items)):
                if not m.navigable and i != m.entry:
                    continue
                for s in Pn.plan(Pn.State("menu", name, i)).steps:
                    if s.after.kind == "menu":
                        self.assertTrue(0 <= s.after.item < len(Pn.MENUS[s.after.menu].items))

    def test_rejects_bad_input(self):
        for bad in ("nosuch", "store.nosuch", "setup:0", "setup:129", "controllers.slider_a"):
            with self.assertRaises(ValueError, msg=bad):
                Pn.plan(bad)

    def test_already_there(self):
        self.assertEqual(Pn.plan("setups", "setups").buttons, [])
        self.assertEqual(Pn.plan("setup:65", "setup:65").buttons, [])


class Cli(unittest.TestCase):
    def test_plan_prints_buttons(self):
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            Pn.main(["plan", "store.dump", "--then", "enter", "--return"])
        self.assertIn("buttons: setups store right right enter setups", out.getvalue())

    def test_plan_refuses_delete(self):
        with self.assertRaises(SystemExit):
            Pn.main(["plan", "store.delete", "--then", "enter"])


if __name__ == "__main__":
    unittest.main()
