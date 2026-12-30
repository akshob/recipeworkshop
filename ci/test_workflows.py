import unittest

import yaml

from test_ci import ROOT


def workflow(name):
    return yaml.load((ROOT / f".github/workflows/{name}.yml").read_text(), Loader=yaml.BaseLoader)


class WorkflowContracts(unittest.TestCase):
    def test_pins_permissions_hosted_only_and_checkout_credentials(self):
        for name in ("ci", "testflight"):
            document = workflow(name)
            self.assertEqual(document["permissions"]["contents"], "read")
            self.assertTrue(all(value == "read" for value in document["permissions"].values()))
            for job in document["jobs"].values():
                self.assertIn(job["runs-on"], ("ubuntu-24.04", "xcode-27"))
                self.assertIn("timeout-minutes", job)
                self.assertNotIn("permissions", job)
                for step in job.get("steps", []):
                    if "uses" in step:
                        self.assertRegex(step["uses"], r"^[A-Za-z0-9_./-]+@[0-9a-f]{40}$")
                        if step["uses"].startswith("actions/checkout@"):
                            self.assertEqual(step["with"]["persist-credentials"], "false")

    def test_ci_is_automatic_and_no_service_permissions_or_secrets(self):
        document = workflow("ci")
        self.assertEqual(set(document["on"]), {"pull_request", "push"})
        self.assertEqual(document["on"]["push"], {"branches": ["main"]})
        self.assertEqual(document["concurrency"]["cancel-in-progress"], "true")
        text = (ROOT / ".github/workflows/ci.yml").read_text()
        self.assertNotIn("secrets.", text)
        self.assertNotIn("environment:", text)
        for name in ("ios", "android"):
            self.assertEqual(document["jobs"][name]["needs"], "checks")
        self.assertEqual(set(document["jobs"]["release-checks"]["needs"]),
                         {"checks", "ios", "android", "catalog", "website", "worker"})

    def test_testflight_is_manual_owner_only_even_on_reruns(self):
        document = workflow("testflight")
        self.assertEqual(set(document["on"]), {"workflow_dispatch"})
        self.assertEqual(document["concurrency"]["cancel-in-progress"], "false")
        for job in document["jobs"].values():
            self.assertIn("github.actor == github.repository_owner", job["if"])
            self.assertIn("github.triggering_actor == github.repository_owner", job["if"])
            self.assertIn("github.ref == 'refs/heads/main'", job["if"])
        upload = document["jobs"]["upload"]
        self.assertEqual(upload["environment"], "testflight")
        self.assertEqual(upload["needs"], "gate")
        text = (ROOT / ".github/workflows/testflight.yml").read_text()
        self.assertNotIn("actions/cache@", text)
        self.assertNotIn("download-artifact@", text)
        self.assertIn('ci/release-guard.py "$GITHUB_SHA"', text)
        paths = "\n".join(step.get("with", {}).get("path", "")
                          for step in upload["steps"] if "upload-artifact@" in step.get("uses", ""))
        self.assertIn("symbols.tar.gz.age", paths)
        for unsafe in ("*.ipa", "*.p8", ".xcarchive", "/dSYMs", "upload.log"):
            self.assertNotIn(unsafe, paths)

    def test_android_owner_smoke_and_ios_exact_results_are_wired(self):
        script = (ROOT / "ci/android-emulator.sh").read_text()
        self.assertIn("--serial emulator-5554 --replace-debug-state", script)
        self.assertIn("install --no-streaming -r", script)
        text = (ROOT / ".github/workflows/ci.yml").read_text()
        self.assertIn("python3 -m unittest discover -s app/android/smoke", text)
        self.assertNotIn("connectedDebugAndroidTest", text + script)
        ios = (ROOT / "ci/ios-checks.sh").read_text()
        self.assertIn("for device in phone duo", ios)
        self.assertIn("check-ios-results.py", ios)


if __name__ == "__main__":
    unittest.main()
