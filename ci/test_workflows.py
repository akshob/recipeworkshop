import subprocess
import unittest

import yaml

from job_contract import IOS_JOBS, LANE_JOBS, REQUIRED_JOBS, hosted_labels
from test_ci import EvidenceAPI, REPO, ROOT, evidence

IOS_RUNNER = "${{ github.event_name == 'push' && 'ubuntu-24.04' || 'xcode-27' }}"
MAIN_IF = "github.event_name == 'push' && github.ref == 'refs/heads/main'"
PR_IF = "github.event_name == 'pull_request'"


def workflow(name):
    return yaml.load((ROOT / f".github/workflows/{name}.yml").read_text(), Loader=yaml.BaseLoader)


class WorkflowContracts(unittest.TestCase):
    def test_pins_permissions_hosted_only_and_checkout_credentials(self):
        for name in ("ci", "testflight"):
            document = workflow(name)
            self.assertEqual(document["permissions"]["contents"], "read")
            self.assertTrue(all(value == "read" for value in document["permissions"].values()))
            for job_id, job in document["jobs"].items():
                if name == "ci" and job_id == "ios":
                    self.assertEqual(job["runs-on"], IOS_RUNNER)
                else:
                    self.assertIn(job["runs-on"], ("ubuntu-24.04", "xcode-27"))
                self.assertIn("timeout-minutes", job)
                if name == "ci" and job_id == "release-checks":
                    self.assertEqual(job["permissions"],
                                     {"contents": "read", "actions": "read", "checks": "read"})
                elif name == "ci" and job_id == "ios":
                    self.assertEqual(job["permissions"], {"contents": "read", "statuses": "read"})
                else:
                    self.assertNotIn("permissions", job)
                for step in job.get("steps", []):
                    if "uses" in step:
                        self.assertRegex(step["uses"], r"^[A-Za-z0-9_./-]+@[0-9a-f]{40}$")
                        if step["uses"].startswith("actions/checkout@"):
                            self.assertEqual(step["with"]["persist-credentials"], "false")

    def test_ci_is_automatic_and_no_service_permissions_or_secrets(self):
        document = workflow("ci")
        self.assertEqual(document["permissions"], {"contents": "read"})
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
        self.assertEqual(document["permissions"],
                         {"contents": "read", "actions": "read", "checks": "read"})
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
        self.assertIn('--report "$RUNNER_TEMP/ci-eligibility.json"', text)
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
        self.assertNotIn("for device", ios)
        self.assertIn('case "$device" in', ios)
        self.assertIn("com.apple.CoreSimulator.SimDeviceType.iPhone-18-Pro", ios)
        self.assertIn("com.apple.CoreSimulator.SimDeviceType.iPhone-Duo", ios)
        self.assertIn("com.apple.CoreSimulator.SimRuntime.iOS-27-2-iPhone19-4", ios)
        self.assertIn("source ci/xcodegen.sh", ios)
        self.assertIn("swift test --package-path app/ios-core", ios)
        self.assertIn("swift test --package-path app/ios\n", ios)
        self.assertIn("swift test --package-path app/ios -c release", ios)
        self.assertEqual(ios.count("xcodebuild test "), 1)
        self.assertIn("-maximum-test-execution-time-allowance 240", ios)
        self.assertNotIn("-only-testing", ios)
        self.assertNotIn("-skip-testing", ios)
        self.assertIn("check-ios-results.py", ios)

    def test_ios_matrix_names_bounds_and_independent_outputs(self):
        jobs = workflow("ci")["jobs"]
        ios = jobs["ios"]
        strategy = ios["strategy"]
        self.assertEqual(strategy["fail-fast"], "false")
        self.assertEqual(strategy["max-parallel"], "2")
        self.assertEqual(ios["timeout-minutes"], "50")
        self.assertGreaterEqual(int(ios["timeout-minutes"]), 35)
        self.assertEqual(ios["name"], "${{ matrix.job_name }}")
        destinations = strategy["matrix"]["include"]
        self.assertEqual(len(destinations), 2)
        self.assertEqual(
            {entry["destination"]: entry["job_name"] for entry in destinations}, IOS_JOBS
        )
        self.assertEqual(ios["env"]["IOS_DESTINATION"], "${{ matrix.destination }}")
        self.assertIn('bash ci/ios-checks.sh "$IOS_DESTINATION"',
                      [step.get("run") for step in ios["steps"]])
        cache = next(step for step in ios["steps"] if step.get("uses", "").startswith("actions/cache@"))
        for field in ("key", "restore-keys"):
            for key in cache["with"][field].splitlines():
                self.assertIn("${{ matrix.destination }}", key)
                self.assertIn("${{ github.ref }}", key)
                self.assertIn("${{ github.event_name }}", key)
        artifact = next(step for step in ios["steps"]
                        if step.get("uses", "").startswith("actions/upload-artifact@"))
        self.assertEqual(artifact["if"], "always() && github.event_name == 'pull_request'")
        for value in ("${{ matrix.destination }}", "${{ github.sha }}", "${{ github.run_attempt }}"):
            self.assertIn(value, artifact["with"]["name"])
        self.assertEqual(artifact["with"]["path"],
                         "${{ runner.temp }}/RecipeWorkshop-${{ matrix.destination }}.xcresult")
        expanded_names = [job["name"] for key, job in jobs.items() if key != "ios"]
        expanded_names.extend(entry["job_name"] for entry in destinations)
        self.assertEqual(len(expanded_names), len(REQUIRED_JOBS))
        self.assertEqual(set(expanded_names), REQUIRED_JOBS)
        for key, job in jobs.items():
            names = IOS_JOBS.values() if key == "ios" else (job["name"],)
            for name in names:
                for event in ("push", "pull_request"):
                    runner = ("ubuntu-24.04" if event == "push" else "xcode-27") if key == "ios" else job["runs-on"]
                    self.assertEqual(hosted_labels(name, event), [runner])

    def test_main_portable_split_and_required_bounded_status_wait(self):
        ios = workflow("ci")["jobs"]["ios"]
        self.assertEqual(ios["runs-on"], IOS_RUNNER)
        self.assertNotIn("GH_TOKEN", ios["env"])
        self.assertNotIn("DEVELOPER_DIR", ios["env"])
        steps = ios["steps"]
        phone = next(step for step in steps if "Portable phone" in step.get("name", ""))
        duo = next(step for step in steps if "Portable Duo" in step.get("name", ""))
        self.assertEqual(phone["if"], MAIN_IF + " && matrix.destination == 'phone'")
        self.assertEqual(duo["if"], MAIN_IF + " && matrix.destination == 'duo'")
        self.assertIn("swift test --package-path app/ios-core\n", phone["run"])
        self.assertIn("swift test --package-path app/ios\n", phone["run"])
        self.assertNotIn("-c release", phone["run"])
        self.assertIn("swift test --package-path app/ios -c release", duo["run"])
        self.assertIn("swiftc -frontend -parse\n", duo["run"])
        self.assertIn("swiftc -frontend -parse -D DEBUG", duo["run"])
        for directory in ("app/ios/Sources", "app/ios/Tests", "app/ios/UITests",
                          "app/ios-core/Sources", "app/ios-core/Tests"):
            self.assertEqual(duo["run"].count(directory), 2)
        for step in (phone, duo):
            self.assertIn("set -euo pipefail", step["run"])
            self.assertNotIn("|| true", step["run"])
        wait = next(step for step in steps if "ci/ios-status.py wait" in step.get("run", ""))
        self.assertEqual(wait["if"], MAIN_IF)
        self.assertEqual(wait["run"], 'python3 ci/ios-status.py wait "$IOS_DESTINATION"')
        self.assertEqual(wait["env"], {"GH_TOKEN": "${{ github.token }}"})
        self.assertEqual(wait["timeout-minutes"], "35")
        self.assertLess(int(wait["timeout-minutes"]), int(ios["timeout-minutes"]))
        self.assertEqual([step for step in steps if "GH_TOKEN" in step.get("env", {})], [wait])
        self.assertNotIn("continue-on-error", ios)
        for step in steps:
            self.assertNotIn("continue-on-error", step)
        native = next(step for step in steps if step.get("run") == 'bash ci/ios-checks.sh "$IOS_DESTINATION"')
        self.assertEqual(native["if"], PR_IF)
        self.assertEqual(native["env"]["DEVELOPER_DIR"], "/Applications/Xcode_27.2.app/Contents/Developer")
        self.assertNotIn("GH_TOKEN", native["env"])
        # No new artifact or distribution uploader is added for the main proxy jobs.
        uploads = [step for step in steps if "upload" in step.get("uses", "")]
        self.assertEqual(len(uploads), 1)
        self.assertEqual(uploads[0]["if"], "always() && github.event_name == 'pull_request'")

    def test_ios_script_rejects_bad_destinations_before_native_tools(self):
        for args in ([], ["invalid"], ["phone", "duo"]):
            with self.subTest(args=args):
                result = subprocess.run(
                    ["bash", "ci/ios-checks.sh", *args], cwd=ROOT,
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("xcodebuild", result.stderr)


class AggregateTests(unittest.TestCase):
    def aggregate(self, event, selected, overrides=None, configure=None):
        job = workflow("ci")["jobs"]["release-checks"]
        self.assertEqual(job["if"], "always()")
        step = next(step for step in job["steps"] if "run" in step)
        self.assertEqual(step["run"],
                         'python3 ci/ci_evidence.py aggregate --report "$RUNNER_TEMP/ci-coverage.json"')
        self.assertEqual(step["env"]["RESULTS"], "${{ toJSON(needs) }}")
        self.assertEqual(step["env"]["GH_TOKEN"], "${{ github.token }}")
        flags = {lane: str(lane in selected).lower()
                 for lane in ("ios", "android", "catalog", "website", "worker")}
        needs = {
            lane: {"result": "success" if flags[lane] == "true" else "skipped"}
            for lane in flags
        }
        needs["checks"] = {"result": "success", "outputs": flags}
        api = EvidenceAPI(event=event)
        api.run.update(event=event, status="in_progress", conclusion=None)
        api.job("Release checks").update(status="in_progress", conclusion=None)
        for lane, names in LANE_JOBS.items():
            if lane not in selected:
                for name in names:
                    api.job(name).update(conclusion="skipped", steps=[])
        for lane, result in (overrides or {}).items():
            needs[lane]["result"] = result
            for name in LANE_JOBS.get(lane, {"Checks"}):
                api.job(name)["conclusion"] = "cancelled" if result == "abandoned" else result
        if configure:
            configure(api)
        self.last_api = api
        try:
            self.last_report = evidence.aggregate(REPO, api.run, needs, event, api)
        except ValueError:
            return 1
        return 0

    def test_push_requires_successful_ios_matrix_and_all_other_lanes(self):
        lanes = {"ios", "android", "catalog", "website", "worker"}
        self.assertEqual(self.aggregate("push", lanes), 0)
        for lane in lanes | {"checks"}:
            for result in ("failure", "cancelled", "skipped"):
                with self.subTest(lane=lane, result=result):
                    self.assertNotEqual(self.aggregate("push", lanes, {lane: result}), 0)
        # A main push cannot use PR-style routing to skip the matrix.
        self.assertNotEqual(self.aggregate("push", lanes - {"ios"}), 0)

    def test_pr_routing_and_failed_ios_matrix(self):
        for lanes in (set(), {"ios"}, {"android"}):
            self.assertEqual(self.aggregate("pull_request", lanes), 0)
        for result in ("failure", "cancelled", "skipped"):
            self.assertNotEqual(self.aggregate("pull_request", {"ios"}, {"ios": result}), 0)

    def test_abandoned_matrix_needs_positive_proof_for_each_nonpassing_job(self):
        lanes = set(LANE_JOBS)
        def gaps(api):
            for name in IOS_JOBS.values():
                api.gap(name)
        def mixed(api):
            api.job("iOS iPhone")["conclusion"] = "success"
            api.gap("iOS Duo")
        for event in ("push", "pull_request"):
            with self.subTest(event=event):
                self.assertEqual(self.aggregate(event, lanes, {"ios": "abandoned"}, gaps), 0)
                self.assertEqual(set(self.last_report["missing_coverage"]), set(IOS_JOBS.values()))
                self.assertNotIn("iOS Duo", self.last_report["passed"])
                self.assertNotEqual(self.aggregate(event, lanes, {"ios": "abandoned"}), 0)
                self.assertEqual(self.aggregate(event, lanes, {"ios": "failure"}, mixed), 0)
                self.assertEqual(self.last_report["missing_coverage"], ["iOS Duo"])
                # A success-only needs value is not a substitute for consistent evidence.
                self.assertNotEqual(self.aggregate(event, lanes, configure=gaps), 0)
                self.assertNotEqual(self.aggregate(event, lanes, {"ios": "skipped"}, gaps), 0)

    def test_picked_up_linux_test_or_status_wait_failures_and_timeouts_are_blocking(self):
        for result in ("failure", "timed_out", "cancelled"):
            def picked_up(api):
                api.job("iOS iPhone")["conclusion"] = "success"
                api.job("iOS Duo").update(
                    conclusion=result, steps=[
                        {"name": "Portable checks", "conclusion": "success"},
                        {"name": "Require trusted external simulator evidence", "conclusion": result},
                    ],
                )
            with self.subTest(result=result):
                self.assertNotEqual(self.aggregate(
                    "push", set(LANE_JOBS), {"ios": "failure"}, picked_up
                ), 0)

    def test_old_xcode_main_gaps_and_ubuntu_pr_gaps_are_not_accepted(self):
        for event, wrong in (("push", ["xcode-27"]), ("pull_request", ["ubuntu-24.04"])):
            def wrong_labels(api):
                for name in IOS_JOBS.values():
                    api.gap(name)["labels"] = wrong
            with self.subTest(event=event):
                self.assertNotEqual(self.aggregate(
                    event, set(LANE_JOBS), {"ios": "abandoned"}, wrong_labels
                ), 0)

    def test_runner_gap_cannot_cover_an_actual_failure_or_unknown_job(self):
        lanes = set(LANE_JOBS)
        def gaps(api):
            for name in IOS_JOBS.values():
                api.gap(name)
        self.assertNotEqual(self.aggregate(
            "push", lanes, {"ios": "abandoned", "android": "failure"}, gaps
        ), 0)
        def wrong(api):
            gaps(api)
            api.job("iOS Duo")["name"] = "Wrong iOS job"
        self.assertNotEqual(self.aggregate("push", lanes, {"ios": "abandoned"}, wrong), 0)
        def manual(api):
            gaps(api)
            job = api.job("iOS Duo")
            api.annotations[job["id"]][0]["message"] = "The operation was canceled."
        self.assertNotEqual(self.aggregate("push", lanes, {"ios": "abandoned"}, manual), 0)


if __name__ == "__main__":
    unittest.main()
