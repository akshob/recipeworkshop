#!/usr/bin/env python3
"""Short real-UI smoke on an explicitly selected, disposable CI emulator. Never discovers devices."""

import argparse
import json
import os
import re
import subprocess
import time
import unicodedata
import xml.etree.ElementTree as ET

PACKAGE = "org.recipeworkshop.android.debug"
MAIN = f"{PACKAGE}/org.recipeworkshop.android.MainActivity"
DUMP_PATH = "/data/local/tmp/recipeworkshop-smoke.xml"
MAX_OS_ANR_WAITS = 2
OS_ANR_WAIT_COOLDOWN = 15.0
OS_ANR_BACKOFF_MAX = 5.0
OS_ANR_TITLE = re.compile(
    r"(System UI|Launcher|Launcher3|Pixel Launcher|Quickstep) (?:isn't|is not) responding\.?"
)


class OsAnrPending(ValueError):
    """Keep polling a positively identified OS ANR within the current deadline."""


def emulator_serial(value):
    if not re.fullmatch(r"emulator-[0-9]+", value):
        raise argparse.ArgumentTypeError("An explicit emulator-NNNN serial is required; hardware is forbidden.")
    return value


def find_node(xml, label):
    """Use actual accessibility nodes, not hardcoded screen coordinates."""
    tree = ET.fromstring(xml) if isinstance(xml, (str, bytes)) else xml
    for node in tree.iter("node"):
        # Compose may merge a clickable card's title/meta into one accessibility
        # node. Accept a complete text entry, not substrings (Save != Saved).
        matches = any(
            re.search(r"(?:^|[\n,])\s*" + re.escape(label) + r"\s*(?:$|[\n,])", value)
            for value in (node.get("text", ""), node.get("content-desc", ""))
        )
        if matches and node.get("enabled") == "true":
            bounds = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
            if bounds:
                left, top, right, bottom = map(int, bounds.groups())
                if right > left and bottom > top:
                    return ((left + right) // 2, (top + bottom) // 2)
    return None


def safe_diagnostic(value, limit=120):
    value = " ".join("".join(c for c in value if not unicodedata.category(c).startswith("C")).split())
    value = re.sub(r"https?://\S+|(?:/[^\s,;]+)+", "[redacted-url/path]", value)
    value = re.sub(r"\b[^\s@]+@[^\s@]+\b", "[redacted-email]", value)
    value = re.sub(r"\b[A-Za-z0-9_=-]{32,}\b", "[redacted-token]", value)
    return value[:limit] + ("…" if len(value) > limit else "")


def android_ui_diagnostic(tree):
    """Bounded framework-only context, never a raw XML dump or editable values."""
    nodes = list(tree.iter("node"))
    details = []
    for index, node in enumerate(nodes):
        if index and not any(node.get(key) for key in ("text", "content-desc", "resource-id")):
            continue
        editable = (node.get("password") == "true" or node.get("editable") == "true" or
                    any(kind in node.get("class", "") for kind in ("EditText", "AutoCompleteTextView")))
        resource_id = node.get("resource-id", "")
        widget = node.get("class", "")
        detail = {
            "id": resource_id[:120] if re.fullmatch(r"android:id/[A-Za-z0-9_]+", resource_id) else "",
            "class": widget[:120] if re.fullmatch(r"(?:android|com\.android)(?:\.[A-Za-z0-9_$]+)+", widget) else "",
            "text": "[redacted-input]" if editable else safe_diagnostic(node.get("text", "")),
            "desc": "[redacted-input]" if editable else safe_diagnostic(node.get("content-desc", "")),
            "enabled": safe_diagnostic(node.get("enabled", "")),
            "clickable": safe_diagnostic(node.get("clickable", "")),
            "bounds": safe_diagnostic(node.get("bounds", "")),
        }
        details.append(detail)
        if len(details) == 8:
            break
    return (f"rotation={safe_diagnostic(tree.get('rotation', '?'))}; nodes={len(nodes)}; "
            f"controls={json.dumps(details, ensure_ascii=True)}")[:2400]


def os_anr_wait(tree):
    """Only a framework ANR for an allowlisted OS component may select Wait."""
    nodes = list(tree.iter("node"))
    if {n.get("package") for n in nodes if n.get("package")} != {"android"}:
        return None
    texts = [" ".join(n.get("text", "").replace("’", "'").split()) for n in nodes]
    titles = [
        match.group(1) for node, text in zip(nodes, texts)
        if node.get("package") == "android" and (match := OS_ANR_TITLE.fullmatch(text))
    ]
    if len(titles) != 1:
        return None
    # Refuse mixed/ambiguous crash, app-ANR or permission content even if the
    # known OS title also appears somewhere in the same root.
    if any("permission" in n.get("resource-id", "").lower() for n in nodes):
        return None
    for text in texts:
        folded = text.casefold()
        if ("keeps stopping" in folded or "has stopped" in folded or
                ("responding" in folded and not OS_ANR_TITLE.fullmatch(text))):
            return None
    buttons = [
        n for n in nodes
        if n.get("package") == "android" and n.get("resource-id") == "android:id/aerr_wait" and n.get("text") == "Wait"
        and n.get("enabled") == "true" and n.get("clickable") == "true"
        and n.get("visible-to-user") != "false"
    ]
    if len(buttons) == 1 and (position := find_node(buttons[0], "Wait")):
        return titles[0], position
    return None


class Smoke:
    def __init__(self, adb, serial):
        self.adb = adb
        self.serial = emulator_serial(serial)
        self.visible_packages = []
        self.android_ui = None
        self.os_anr_waits = 0
        self.os_anr_active_target = None
        self.os_anr_last_wait = None

    def run(self, *args):
        return subprocess.run(
            [self.adb, "-s", self.serial, *args], check=True, capture_output=True, text=True, timeout=30
        ).stdout

    def wait(self, description, probe, timeout=25):
        deadline = time.monotonic() + timeout
        last_error = None
        os_anr_backoff = 1.0
        while time.monotonic() < deadline:
            delay = 0.3
            try:
                value = probe()
                if value:
                    return value
                os_anr_backoff = 1.0
            except (subprocess.SubprocessError, ET.ParseError, ValueError) as error:
                last_error = error
                if isinstance(error, OsAnrPending):
                    delay = os_anr_backoff
                    os_anr_backoff = min(OS_ANR_BACKOFF_MAX, os_anr_backoff * 2)
                else:
                    os_anr_backoff = 1.0
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            # Do not let recovery backoff skip the final readiness window.
            if remaining <= OS_ANR_BACKOFF_MAX:
                delay = min(delay, 0.3)
            time.sleep(min(delay, remaining))
        raise AssertionError(f"Timed out: {description}; last UI packages: {self.visible_packages}; "
                             f"last Android-only UI (check AVD readiness; no unrecognized dialog action taken): "
                             f"{self.android_ui}; "
                             f"last error: {last_error}")

    def fresh_tree(self):
        # A zero exit code does not mean uiautomator produced a new hierarchy.
        self.run("shell", "rm", "-f", DUMP_PATH)
        output = self.run("shell", "uiautomator", "dump", DUMP_PATH)
        if "ERROR:" in output.upper():
            raise ValueError(f"UI dump failed: {output.strip()}")
        tree = ET.fromstring(self.run("exec-out", "cat", DUMP_PATH))
        if tree.tag != "hierarchy" or tree.find("node") is None:
            raise ValueError("UI dump has no valid hierarchy.")
        self.visible_packages = sorted({node.get("package") for node in tree.iter("node") if node.get("package")})
        self.android_ui = android_ui_diagnostic(tree) if self.visible_packages == ["android"] else None
        if action := os_anr_wait(tree):
            target, position = action
            if target == self.os_anr_active_target:
                raise OsAnrPending(f"Awaiting {target} OS ANR recovery after Wait; same dialog not tapped again.")
            if self.os_anr_waits >= MAX_OS_ANR_WAITS:
                raise OsAnrPending(f"OS ANR Wait budget exhausted ({MAX_OS_ANR_WAITS}); awaiting recovery within deadline.")
            now = time.monotonic()
            if self.os_anr_last_wait is not None and now - self.os_anr_last_wait < OS_ANR_WAIT_COOLDOWN:
                raise OsAnrPending(f"Awaiting {target} OS ANR recovery during Wait cooldown.")
            self.os_anr_waits += 1
            self.os_anr_active_target = target
            self.os_anr_last_wait = now
            self.run("shell", "input", "tap", *map(str, position))
            print(f"Selected visible Wait for {target} OS ANR ({self.os_anr_waits}/{MAX_OS_ANR_WAITS}).")
            # The existing wait loop must obtain a fresh tree and still prove
            # its original assertion within its original deadline.
            raise OsAnrPending(f"Selected Wait for recognized {target} OS ANR; awaiting fresh UI.")
        if self.visible_packages == ["android"]:
            # Never mistake an unknown framework dialog's text/buttons for an
            # app assertion or action (including crashes and permission UI).
            raise ValueError("Unrecognized Android-only UI; no dialog action taken.")
        # Only a successfully read, non-dialog tree proves the prior OS dialog
        # disappeared. Invalid dumps and unknown framework dialogs do not rearm Wait.
        self.os_anr_active_target = None
        return tree

    def node_any(self, *labels):
        tree = self.fresh_tree()
        return next((found for label in labels if (found := find_node(tree, label))), None)

    def node(self, label):
        return self.node_any(label)

    def see(self, label, timeout=25):
        return self.wait(f"visible UI: {label}", lambda: self.node(label), timeout=timeout)

    def tap(self, label, scroll=False):
        if scroll:
            for _ in range(6):
                tree = self.wait("fresh scroll hierarchy", self.fresh_tree)
                position = find_node(tree, label)
                if position:
                    break
                areas = [node for node in tree.iter("node") if node.get("scrollable") == "true"]
                if not areas:
                    raise AssertionError(f"No scrollable UI while finding {label}")
                bounds = list(map(int, re.findall(r"\d+", areas[0].get("bounds"))))
                left, top, right, bottom = bounds
                x = (left + right) // 2
                self.run("shell", "input", "swipe", str(x), str(top + (bottom - top) * 4 // 5),
                         str(x), str(top + (bottom - top) // 5), "300")
            else:
                raise AssertionError(f"Could not scroll to {label}")
        x, y = self.see(label)
        self.run("shell", "input", "tap", str(x), str(y))

    def persisted(self):
        raw = self.run("exec-out", "run-as", PACKAGE, "cat", "shared_prefs/workshop-local-v1.xml")
        root = ET.fromstring(raw)
        return json.loads(root.find("./string[@name='state']").text)

    def execute(self):
        # Refuse even a mislabelled non-emulator target. Never discovers, installs or provisions.
        if self.run("shell", "getprop", "ro.kernel.qemu").strip() != "1":
            raise AssertionError("Target is not an Android emulator.")
        if self.run("shell", "getprop", "sys.boot_completed").strip() != "1":
            raise AssertionError("CI must wait for the AVD to finish booting and unlock it.")
        try:
            self.run("shell", "am", "force-stop", PACKAGE)
            if self.run("shell", "pm", "clear", PACKAGE).strip() != "Success":
                raise AssertionError("Could not clear the disposable Debug application's state.")
            self.run("shell", "am", "start", "-W", "-n", MAIN)
            self.see("Local demo · synthetic recipes", timeout=60)
            position = self.wait(
                "visible meal picker button",
                lambda: self.node_any("Breakfast ▾", "Lunch ▾", "Dinner ▾"),
            )
            self.run("shell", "input", "tap", *map(str, position))
            self.tap("Lunch")  # Actual visible choice; independent of local time. No app reset entry point.
            self.see("Lunch ▾")
            self.tap("View recipe", scroll=True)
            self.tap("Save")
            self.see("Saved ✓")
            saved = self.wait(
                "durably saved favorite and recipe snapshot",
                lambda: (state if state.get("favorites") and state.get("screen") == "RECIPE" else None)
                if (state := self.persisted()) else None,
            )
            title = saved["recipe"]["title"]
            recipe_id = saved["recipe"]["id"]
            self.run("shell", "am", "force-stop", PACKAGE)  # Actual process death, NOT Activity.recreate().
            self.run("shell", "am", "start", "-W", "-n", MAIN)  # No reseeding.
            self.see(title)
            self.see("Saved ✓")
            self.tap("Back")
            self.tap("Saved")
            self.see("Your kitchen shelf")
            self.see(title)
            if recipe_id not in self.persisted()["favorites"]:
                raise AssertionError("Favorite lost on actual relaunch.")
            print("PASS: debug launch → Lunch picker → recipe takeover → save → force-stop → relaunch → Saved shelf")
        finally:
            self.run("shell", "am", "force-stop", PACKAGE)
            self.run("shell", "rm", "-f", DUMP_PATH)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", required=True, help="Path to the project-local platform-tools/adb")
    parser.add_argument("--serial", default=os.environ.get("ANDROID_SERIAL"), type=emulator_serial,
                        help="Explicit emulator-NNNN, or a dedicated ANDROID_SERIAL")
    parser.add_argument("--replace-debug-state", required=True, action="store_true",
                        help="Acknowledge adb shell pm clear of ONLY the disposable Debug app")
    args = parser.parse_args()
    if not args.serial:
        parser.error("--serial or a dedicated ANDROID_SERIAL is required")
    Smoke(args.adb, args.serial).execute()


if __name__ == "__main__":
    main()
