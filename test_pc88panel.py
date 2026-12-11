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


class Navigate(unittest.TestCase):
    def test_always_starts_on_anchor(self):
        for target in ("store.dump", "global.midi_in", "program", "setups", "internal_voices", "setup:12"):
            p = Pn.navigate(target)
            self.assertEqual(p.buttons[0], "setups", target)

    def test_iv_anchor(self):
        self.assertEqual(Pn.navigate("program", anchor="iv", return_to=None).buttons[0], "iv")

    def test_dump_setup_sequence(self):
        p = Pn.navigate("store.dump", setup=65, then="enter")
        self.assertEqual(p.buttons, ["setups", "k6", "k5", "enter", "store", "right", "right", "enter", "setups"])

    def test_no_current_state_parameter(self):
        import inspect
        self.assertNotIn("current", inspect.signature(Pn.navigate).parameters)

    def test_refuses_destructive(self):
        for t in ("store.delete", "store.replace", "global.reset"):
            with self.assertRaises(Pn.UnsafeError):
                Pn.navigate(t, setup=65 if t.startswith("store") else None, then="enter")

    def test_allows_destructive_when_told(self):
        p = Pn.navigate("store.delete", setup=65, then="enter", allow_destructive=True)
        self.assertEqual(p.buttons[-2:], ["enter", "setups"])

    def test_ends_on_anchor_or_stays(self):
        self.assertEqual(Pn.navigate("store.dump").buttons[-1], "setups")
        self.assertEqual(Pn.navigate("store.dump", return_to=None).end, Pn.parse_state("store.dump"))

    def test_mode_target_not_doubled(self):
        self.assertEqual(Pn.navigate("setups", return_to=None).buttons, ["setups"])
        self.assertEqual(Pn.navigate("setup:7", return_to=None).buttons, ["setups", "k7", "enter"])

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            Pn.navigate("program", anchor="global")
        with self.assertRaises(ValueError):
            Pn.navigate("program", anchor="iv", setup=3)
        with self.assertRaises(ValueError):
            Pn.navigate("store.dump", setup=200)


class Perform(unittest.TestCase):
    def test_dump_action(self):
        p = Pn.perform("store.dump", "enter", setup=65)
        self.assertEqual(p.buttons, ["setups", "k6", "k5", "enter", "store", "right", "right", "enter", "setups"])

    def test_starts_on_anchor_ends_on_anchor(self):
        p = Pn.perform("velocity.offset", ["wheel:3"])
        self.assertEqual((p.buttons[0], p.buttons[-1]), ("setups", "setups"))

    def test_drift_into_delete_refused(self):
        with self.assertRaises(Pn.UnsafeError):
            Pn.perform("store.dump", "right enter", setup=65)

    def test_global_change_needs_flag(self):
        with self.assertRaises(Pn.UnsafeError):
            Pn.perform("global.midi_in", ["wheel:1"])
        self.assertIn("wheel:-1", Pn.perform("global.midi_in", ["wheel:-1"], allow_global=True).buttons)

    def test_cursor_off_menu_refused(self):
        with self.assertRaises(Pn.UnsafeError):
            Pn.perform("store.delete", "right")
        with self.assertRaises(Pn.UnsafeError):
            Pn.perform("global.local_control", "left")

    def test_unknown_state_blocks_further_presses(self):
        with self.assertRaises(Pn.UnsafeError):
            Pn.perform("program", "s3 enter")
        # but an anchor right after an unmodelled press is fine
        self.assertEqual(Pn.perform("program", "s3 setups", return_to=None).buttons[-1], "setups")

    def test_setup_select_by_digits(self):
        p = Pn.simulate("setups", ["k1", "k2", "enter"])
        self.assertEqual(str(p.end), "setup:12")

    def test_unknown_button_rejected(self):
        with self.assertRaises(ValueError):
            Pn.perform("program", "bogus")

    def test_wheel_message_encoding(self):
        self.assertTrue(Pn.WHEEL.match("wheel:-5") and not Pn.WHEEL.match("wheel:x"))
