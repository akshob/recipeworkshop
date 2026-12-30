import argparse
import os
import sys
import subprocess
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

from emulator_smoke import (
    DUMP_PATH, MAX_OS_ANR_WAITS, OS_ANR_BACKOFF_MAX, OsAnrPending,
    Smoke, emulator_serial, find_node, main,
)


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, duration):
        self.sleeps.append(duration)
        self.now += duration


def app_xml(text="Loading"):
    root = ET.Element("hierarchy")
    ET.SubElement(root, "node", package="org.recipeworkshop.android.debug", text=text,
                  enabled="true", bounds="[10,20][50,80]")
    return ET.tostring(root, encoding="unicode")


def ui_run(xml):
    """Host-only adb seam: every poll reads the current simulated tree."""
    def run(*args):
        if args in (("shell", "rm", "-f", DUMP_PATH), ("shell", "uiautomator", "dump", DUMP_PATH)):
            return ""
        if args == ("exec-out", "cat", DUMP_PATH):
            return xml() if callable(xml) else xml
        if args[:3] == ("shell", "input", "tap"):
            return ""
        raise AssertionError(f"Unexpected smoke command: {args}")
    return run


def dialog_xml(title="System UI isn't responding", wait_text="Wait", wait_id="android:id/aerr_wait",
               enabled="true", clickable="true", package="android", extra="",
               visible="true", bounds="[20,40][100,80]"):
    root = ET.Element("hierarchy", rotation="0")
    panel = ET.SubElement(root, "node", package=package, **{
        "class": "android.widget.FrameLayout", "resource-id": "android:id/parentPanel",
    })
    ET.SubElement(panel, "node", package=package, text=title, **{
        "class": "android.widget.TextView", "resource-id": "android:id/alertTitle",
    })
    ET.SubElement(panel, "node", package=package, text=wait_text, enabled=enabled,
                  clickable=clickable, bounds=bounds, **{
                      "class": "android.widget.Button", "resource-id": wait_id, "visible-to-user": visible,
                  })
    ET.SubElement(panel, "node", package=package, text="Close app", enabled="true",
                  clickable="true", bounds="[120,40][200,80]", **{
                      "class": "android.widget.Button", "resource-id": "android:id/aerr_close",
                  })
    if extra:
        panel.append(ET.fromstring(extra))
    return ET.tostring(root, encoding="unicode")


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

    def test_only_identified_os_anr_selects_visible_wait_then_assertion_still_runs(self):
        app = ('<hierarchy><node package="org.recipeworkshop.android.debug" '
               'text="Local demo · synthetic recipes" enabled="true" bounds="[10,20][50,80]"/></hierarchy>')
        for title in ("System UI isn't responding", "System UI isn’t responding.",
                      "Launcher isn't responding", "Launcher3 is not responding",
                      "Pixel Launcher isn't responding", "Quickstep isn't responding"):
            with self.subTest(title=title):
                smoke = Smoke("unused-adb", "emulator-5554")
                with patch.object(smoke, "run", side_effect=[
                    "", "", dialog_xml(title=title), "", "", "", app,
                ]) as command, patch("emulator_smoke.time.sleep"), patch("builtins.print"):
                    self.assertEqual((30, 50), smoke.see("Local demo · synthetic recipes"))
                self.assertEqual(1, smoke.os_anr_waits)
                self.assertEqual([("shell", "input", "tap", "60", "60")], [
                    call.args for call in command.call_args_list if call.args[:3] == ("shell", "input", "tap")
                ])
                self.assertEqual(2, sum(
                    call.args == ("shell", "rm", "-f", DUMP_PATH) for call in command.call_args_list
                ))
                self.assertIsNone(smoke.android_ui)

    def test_app_failures_crashes_permissions_and_ambiguous_dialogs_never_tapped(self):
        dialogs = [
            dialog_xml(title="Recipe Workshop isn't responding"),
            dialog_xml(title="System UI keeps stopping"),
            dialog_xml(title="System UI has stopped"),
            dialog_xml(title="Recipe Workshop keeps stopping"),
            dialog_xml(title="Allow notifications?", wait_text="Allow", wait_id="android:id/button1"),
            dialog_xml(title="Launcher helper isn't responding"),
            dialog_xml(title="Wait for this app?", wait_text="Wait"),
            dialog_xml(enabled="false"),
            dialog_xml(clickable="false"),
            dialog_xml(visible="false"),
            dialog_xml(bounds="[0,0][0,0]"),
            dialog_xml(wait_id="android:id/button1"),
            dialog_xml(package="org.recipeworkshop.android.debug"),
            dialog_xml(extra='<node package="org.recipeworkshop.android.debug" text="Save"/>'),
            dialog_xml(extra='<node package="android" text="Recipe Workshop isn’t responding"/>'),
            dialog_xml(extra='<node package="android" resource-id="android:id/permission_message" text="Allow?"/>'),
            dialog_xml(extra='<node package="android" resource-id="android:id/aerr_wait" text="Wait" '
                             'enabled="true" clickable="true" bounds="[200,40][300,80]"/>'),
        ]
        for xml in dialogs:
            with self.subTest(xml=xml):
                smoke = Smoke("unused-adb", "emulator-5554")
                with patch.object(smoke, "run", side_effect=["", "", xml]) as command:
                    packages = {n.get("package") for n in ET.fromstring(xml).iter("node") if n.get("package")}
                    if packages == {"android"}:
                        with self.assertRaisesRegex(ValueError, "Unrecognized Android-only UI"):
                            smoke.node("Local demo · synthetic recipes")
                    else:
                        self.assertIsNone(smoke.node("Local demo · synthetic recipes"))
                self.assertEqual(0, smoke.os_anr_waits)
                self.assertEqual(3, command.call_count)  # Only remove, dump, read; never input.

    def test_same_persistent_quickstep_dialog_is_tapped_once_even_after_cooldown(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        clock = FakeClock()
        with patch.object(smoke, "run", side_effect=ui_run(dialog_xml("Quickstep isn't responding"))) as command, \
             patch("emulator_smoke.time.monotonic", side_effect=clock.monotonic), patch("builtins.print"):
            for now in (0, 6, 12, 30, 59):
                clock.now = now
                with self.assertRaises(OsAnrPending):
                    smoke.node("Still missing")
            # A failed dump is not evidence that the dialog disappeared.
            with patch.object(smoke, "run", side_effect=["", "", "not XML"]):
                with self.assertRaises(ET.ParseError):
                    smoke.node("Still missing")
            with self.assertRaisesRegex(OsAnrPending, "same dialog"):
                smoke.node("Still missing")
        self.assertEqual(1, smoke.os_anr_waits)
        self.assertEqual(1, sum(
            call.args[:3] == ("shell", "input", "tap") for call in command.call_args_list
        ))

    def test_global_wait_budget_and_cooldown_never_abort_the_current_deadline(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        clock = FakeClock()
        current = [dialog_xml("Quickstep isn't responding")]
        with patch.object(smoke, "run", side_effect=ui_run(lambda: current[0])) as command, \
             patch("emulator_smoke.time.monotonic", side_effect=clock.monotonic), patch("builtins.print"):
            with self.assertRaisesRegex(OsAnrPending, "awaiting fresh UI"):
                smoke.node("Loading")
            current[0] = app_xml()
            clock.now = 3
            self.assertEqual((30, 50), smoke.node("Loading"))
            current[0] = dialog_xml("Quickstep isn't responding")
            clock.now = 6
            with self.assertRaisesRegex(OsAnrPending, "cooldown"):
                smoke.node("Loading")
            clock.now = 15
            with self.assertRaisesRegex(OsAnrPending, "awaiting fresh UI"):
                smoke.node("Loading")
            current[0] = app_xml()
            clock.now = 18
            self.assertEqual((30, 50), smoke.node("Loading"))
            current[0] = dialog_xml()
            for now in (31, 59):
                clock.now = now
                with self.assertRaisesRegex(OsAnrPending, "budget exhausted"):
                    smoke.node("Loading")  # Retryable, not an early AssertionError.
        self.assertEqual(MAX_OS_ANR_WAITS, smoke.os_anr_waits)
        self.assertEqual(MAX_OS_ANR_WAITS, sum(
            call.args[:3] == ("shell", "input", "tap") for call in command.call_args_list
        ))

    def test_quickstep_can_recover_near_end_of_existing_sixty_second_deadline(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        clock = FakeClock()
        marker = "Local demo · synthetic recipes"
        def tree():
            return dialog_xml("Quickstep isn't responding") if clock.now < 59 else app_xml(marker)
        with patch.object(smoke, "run", side_effect=ui_run(tree)) as command, \
             patch("emulator_smoke.time.monotonic", side_effect=clock.monotonic), \
             patch("emulator_smoke.time.sleep", side_effect=clock.sleep), patch("builtins.print"):
            self.assertEqual((30, 50), smoke.see(marker, timeout=60))
        self.assertGreaterEqual(clock.now, 59)
        self.assertLess(clock.now, 60)
        self.assertEqual([1, 2, 4, 5], clock.sleeps[:4])
        self.assertTrue(all(0 < delay <= OS_ANR_BACKOFF_MAX for delay in clock.sleeps))
        self.assertEqual(1, smoke.os_anr_waits)
        self.assertEqual(1, sum(
            call.args[:3] == ("shell", "input", "tap") for call in command.call_args_list
        ))

    def test_spent_global_budget_still_allows_late_recovery_without_another_tap(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        smoke.os_anr_waits = MAX_OS_ANR_WAITS
        clock = FakeClock()
        marker = "Local demo · synthetic recipes"
        def tree():
            return dialog_xml("Quickstep isn't responding") if clock.now < 59 else app_xml(marker)
        with patch.object(smoke, "run", side_effect=ui_run(tree)) as command, \
             patch("emulator_smoke.time.monotonic", side_effect=clock.monotonic), \
             patch("emulator_smoke.time.sleep", side_effect=clock.sleep):
            self.assertEqual((30, 50), smoke.see(marker, timeout=60))
        self.assertGreaterEqual(clock.now, 59)
        self.assertLess(clock.now, 60)
        self.assertEqual(MAX_OS_ANR_WAITS, smoke.os_anr_waits)
        self.assertFalse(any(
            call.args[:3] == ("shell", "input", "tap") for call in command.call_args_list
        ))

    def test_persistent_quickstep_fails_at_full_sixty_second_deadline_not_wait_budget(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        clock = FakeClock()
        with patch.object(smoke, "run", side_effect=ui_run(dialog_xml("Quickstep isn't responding"))), \
             patch("emulator_smoke.time.monotonic", side_effect=clock.monotonic), \
             patch("emulator_smoke.time.sleep", side_effect=clock.sleep), patch("builtins.print"):
            with self.assertRaisesRegex(AssertionError, "Timed out: visible UI: Missing marker") as failure:
                smoke.see("Missing marker", timeout=60)
        self.assertEqual(60, clock.now)
        self.assertEqual(1, smoke.os_anr_waits)
        self.assertIn("Quickstep", str(failure.exception))
        self.assertNotIn("budget exhausted", str(failure.exception))
        self.assertLessEqual(clock.sleeps[-1], 0.3)  # Final polling never extends the original deadline.

    def test_app_anr_after_os_wait_is_never_tapped_or_treated_as_success(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        clock = FakeClock()
        def tree():
            title = "Quickstep isn't responding" if clock.now < 5 else "Recipe Workshop isn't responding"
            return dialog_xml(title)
        with patch.object(smoke, "run", side_effect=ui_run(tree)) as command, \
             patch("emulator_smoke.time.monotonic", side_effect=clock.monotonic), \
             patch("emulator_smoke.time.sleep", side_effect=clock.sleep), patch("builtins.print"):
            with self.assertRaisesRegex(AssertionError, "Timed out: visible UI: Missing marker") as failure:
                smoke.see("Missing marker", timeout=60)
        self.assertEqual(60, clock.now)
        self.assertIn("Recipe Workshop isn't responding", str(failure.exception))
        self.assertEqual(1, sum(
            call.args[:3] == ("shell", "input", "tap") for call in command.call_args_list
        ))

    def test_recognized_os_wait_does_not_extend_original_deadline_or_satisfy_assertion(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        clock = FakeClock()
        with patch.object(smoke, "run", side_effect=ui_run(dialog_xml())), \
             patch("emulator_smoke.time.monotonic", side_effect=clock.monotonic), \
             patch("emulator_smoke.time.sleep", side_effect=clock.sleep), patch("builtins.print"):
            with self.assertRaisesRegex(AssertionError, "Timed out: visible UI: Missing marker"):
                smoke.see("Missing marker")
        self.assertEqual(25, clock.now)
        self.assertEqual(1, smoke.os_anr_waits)

    def test_unrecognized_android_dialog_timeout_has_sanitized_root_controls(self):
        title = ("Unexpected dialog \u202e owner@example.test https://example.test/secret "
                 "/data/private/draft " + "x" * 40)
        extra = ('<node package="android" class="android.widget.EditText" '
                 'resource-id="android:id/input" text="private draft contents" '
                 'content-desc="secret contact" password="true"/>')
        xml = dialog_xml(title=title, wait_text="Allow", wait_id="android:id/button1", extra=extra)
        smoke = Smoke("unused-adb", "emulator-5554")
        with patch.object(smoke, "run", side_effect=["", "", xml]) as command, \
             patch("emulator_smoke.time.monotonic", side_effect=[0, 0, 25]), \
             patch("emulator_smoke.time.sleep"):
            with self.assertRaises(AssertionError) as failure:
                smoke.see("Missing marker")
        message = str(failure.exception)
        for evidence in ("last UI packages: ['android']", "rotation=0", "android:id/alertTitle",
                         "Unexpected dialog", "android.widget.Button", "Allow", "[20,40][100,80]",
                         "[redacted-email]", "[redacted-url/path]", "[redacted-input]", "check AVD readiness"):
            self.assertIn(evidence, message)
        for private in ("owner@example.test", "https://example.test/secret", "/data/private/draft",
                        "x" * 40, "private draft contents", "secret contact", "\u202e"):
            self.assertNotIn(private, message)
        self.assertLessEqual(len(smoke.android_ui), 2400)
        self.assertEqual(3, command.call_count)

    def test_android_only_root_without_text_still_describes_window_geometry(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        xml = ('<hierarchy rotation="1"><node package="android" class="android.widget.FrameLayout" '
               'bounds="[0,0][1080,2400]" enabled="true" clickable="false"/></hierarchy>')
        with patch.object(smoke, "run", side_effect=["", "", xml]):
            with self.assertRaisesRegex(ValueError, "Unrecognized Android-only UI"):
                smoke.node("Missing marker")
        for evidence in ("rotation=1", "android.widget.FrameLayout", "[0,0][1080,2400]"):
            self.assertIn(evidence, smoke.android_ui)

    def test_unknown_framework_dialog_cannot_satisfy_app_target_or_receive_tap(self):
        smoke = Smoke("unused-adb", "emulator-5554")
        xml = dialog_xml(title="Unknown dialog", wait_text="Save", wait_id="android:id/button1")
        with patch.object(smoke, "run", side_effect=["", "", xml]) as command, \
             patch("emulator_smoke.time.monotonic", side_effect=[0, 0, 25]), \
             patch("emulator_smoke.time.sleep"):
            with self.assertRaisesRegex(AssertionError, "Timed out: visible UI: Save"):
                smoke.tap("Save")
        self.assertEqual(3, command.call_count)
        self.assertEqual(0, smoke.os_anr_waits)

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
