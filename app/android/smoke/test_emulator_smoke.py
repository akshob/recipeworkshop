import argparse
import os
import sys
import subprocess
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

from emulator_smoke import DUMP_PATH, Smoke, emulator_serial, find_node, main


class SmokeDriverTest(unittest.TestCase):
    def test_requires_explicit_emulator_and_refuses_hardware(self):
        for value in ("", "physical-serial", "emulator-5554;reboot", "emulator-1\n"):
            with self.assertRaises(argparse.ArgumentTypeError):
                emulator_serial(value)
        self.assertEqual("emulator-5554", emulator_serial("emulator-5554"))
        with patch.object(Smoke, "run", return_value="0"):
            with self.assertRaisesRegex(AssertionError, "not an Android emulator"):
                Smoke("unused-adb", "emulator-5554").execute()

    def test_accessibility_bounds_and_missing_or_disabled_nodes(self):
        xml = """<hierarchy>
          <node text="Save" enabled="false" bounds="[1,2][5,6]"/>
          <node content-desc="Back" enabled="true" bounds="[10,20][50,80]"/>
          <node text="Save" enabled="true" bounds="[20,40][100,80]"/>
        </hierarchy>"""
        self.assertEqual((60, 60), find_node(xml, "Save"))
        self.assertEqual((30, 50), find_node(xml, "Back"))
        self.assertIsNone(find_node(xml, "Missing"))
        merged = '<hierarchy><node text="MAIN&#10;Synthetic fixture&#10;25 min" enabled="true" bounds="[10,20][50,80]"/></hierarchy>'
        self.assertEqual((30, 50), find_node(merged, "Synthetic fixture"))
        self.assertIsNone(find_node(merged, "Synthetic"))
        self.assertIsNone(find_node(xml.replace('text="Save"', 'text="Saved"'), "Save"))

    def test_wait_times_out_instead_of_hanging(self):
        with self.assertRaisesRegex(AssertionError, "Timed out: missing UI"):
            Smoke("unused-adb", "emulator-5554").wait("missing UI", lambda: None, timeout=0)

    def test_node_removes_previous_xml_and_rejects_zero_exit_null_root(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        stale = '<hierarchy><node text="Save" enabled="true" bounds="[1,2][5,6]"/></hierarchy>'
        device_file = [stale]

        def run(*args):
            if args == ("shell", "rm", "-f", DUMP_PATH):
                device_file[0] = None
                return ""
            if args == ("shell", "uiautomator", "dump", DUMP_PATH):
                # Real failure exits zero and leaves any previous file untouched.
                return "ERROR: null root node returned by UiTestAutomationBridge."
            self.fail(f"Failed dump must not read stale XML: {args}")

        with patch.object(smoke, "run", side_effect=run) as command:
            with self.assertRaisesRegex(ValueError, "null root node"):
                smoke.node("Save")
        self.assertIsNone(device_file[0])
        self.assertEqual([
            ("shell", "rm", "-f", DUMP_PATH),
            ("shell", "uiautomator", "dump", DUMP_PATH),
        ], [call.args for call in command.call_args_list])

    def test_node_rejects_missing_malformed_or_empty_dump(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        for raw in ("", "not XML", "<hierarchy>", "<other/>", "<hierarchy/>"):
            with self.subTest(raw=raw), patch.object(smoke, "run", side_effect=["", "", raw]):
                with self.assertRaises((ValueError, ET.ParseError)):
                    smoke.node("Save")
        missing = subprocess.CalledProcessError(1, ["unused-adb", "exec-out", "cat", DUMP_PATH])
        with patch.object(smoke, "run", side_effect=["", "", missing]):
            with self.assertRaises(subprocess.CalledProcessError):
                smoke.node("Save")

    def test_meal_probe_reuses_one_fresh_parsed_tree_for_all_labels(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        xml = '<hierarchy><node text="Dinner ▾" enabled="true" bounds="[10,20][50,80]"/></hierarchy>'
        with patch.object(smoke, "run", side_effect=["", "UI hierarchy dumped", xml]) as command, \
             patch("emulator_smoke.ET.fromstring", wraps=ET.fromstring) as parse:
            self.assertEqual((30, 50), smoke.node_any("Breakfast ▾", "Lunch ▾", "Dinner ▾"))
        self.assertEqual([
            ("shell", "rm", "-f", DUMP_PATH),
            ("shell", "uiautomator", "dump", DUMP_PATH),
            ("exec-out", "cat", DUMP_PATH),
        ], [call.args for call in command.call_args_list])
        parse.assert_called_once_with(xml)

    def test_scenario_uses_standard_clear_visible_lunch_and_actual_relaunch(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        commands = []
        taps = []

        def run(*args):
            commands.append(args)
            if args[:2] == ("shell", "getprop"):
                return "1"
            if args[:3] == ("shell", "pm", "clear"):
                return "Success"
            return ""

        with patch.object(smoke, "run", side_effect=run), \
             patch.object(smoke, "node_any", return_value=(40, 60)), \
             patch.object(smoke, "tap", side_effect=lambda label, **kwargs: taps.append(label)), \
             patch.object(smoke, "persisted", return_value={
                 "favorites": ["fixture"], "screen": "RECIPE",
                 "recipe": {"id": "fixture", "title": "Synthetic fixture"},
             }), patch("builtins.print"):
            smoke.execute()
        self.assertIn(("shell", "pm", "clear", "org.recipeworkshop.android.debug"), commands)
        launches = [args for args in commands if args[:3] == ("shell", "am", "start")]
        self.assertEqual(2, len(launches))
        self.assertEqual(launches[0], launches[1])
        self.assertEqual(["Lunch", "View recipe", "Save", "Back", "Saved"], taps)
        self.assertEqual(1, sum(args[:3] == ("shell", "pm", "clear") for args in commands))
        self.assertEqual(3, sum(args[:3] == ("shell", "am", "force-stop") for args in commands))

    def test_cli_accepts_dedicated_android_serial(self):
        with patch.dict(os.environ, {"ANDROID_SERIAL": "emulator-5554"}), \
             patch.object(sys, "argv", ["smoke", "--adb", "unused-adb", "--replace-debug-state"]), \
             patch.object(Smoke, "execute") as execute:
            main()
            execute.assert_called_once()


if __name__ == "__main__":
    unittest.main()
