import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from job_contract import IOS_JOBS, NATIVE_JOBS

ROOT = Path(__file__).resolve().parents[1]


def load(name, path=None):
    spec = importlib.util.spec_from_file_location(name, ROOT / (path or f"ci/{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


route = load("route")
guard = load("release-guard")
ios = load("check-ios-results")
timings = load("timings")
SHA = "a" * 40
REPO = "owner/recipeworkshop"


class RoutingTests(unittest.TestCase):
    def lanes(self, paths):
        return {key for key, value in route.route(paths).items() if value}

    def test_platform_only(self):
        self.assertEqual(self.lanes(["app/ios/Sources/View.swift"]), {"ios"})
        self.assertEqual(self.lanes(["app/ios-core/Package.swift"]), {"ios"})
        self.assertEqual(self.lanes(["app/android/app/build.gradle.kts"]), {"android"})

    def test_shared_and_workflows(self):
        self.assertEqual(self.lanes(["app/shared/catalog.demo.json"]), {"ios", "android", "catalog", "worker"})
        self.assertEqual(self.lanes(["app/shared/schema.json"]), {"ios", "android", "catalog"})
        for path in (".github/workflows/ci.yml", "ci/route.py", "unknown-input"):
            self.assertEqual(self.lanes([path]), set(route.LANES))

    def test_site_worker_and_content_do_not_build_native(self):
        self.assertEqual(self.lanes(["css/style.scss"]), {"website"})
        self.assertEqual(self.lanes(["app/worker/package-lock.json"]), {"worker"})
        self.assertEqual(self.lanes(["_posts/recipe.md"]), {"website", "catalog"})

    def test_full_even_for_docs_or_no_diff(self):
        for paths in ([], ["README.md"], ["app/worker/index.js"]):
            self.assertTrue(all(route.route(paths, full=True).values()))

    def test_renamed_input_includes_removed_side(self):
        # --no-renames is deliberate: old shared inputs must still route both lanes.
        with tempfile.TemporaryDirectory() as work:
            def git(*args):
                return subprocess.check_output(["git", "-C", work, *args], text=True).strip()
            git("init", "-q")
            git("config", "user.email", "test@example.invalid")
            git("config", "user.name", "Test")
            old = Path(work) / "app/shared"
            old.mkdir(parents=True)
            (old / "contract.json").write_text("{}")
            git("add", ".")
            git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")
            (old / "contract.json").rename(Path(work) / "README.md")
            git("add", "-A")
            git("commit", "-qm", "rename")
            paths = git("diff", "--name-only", "--no-renames", base, "HEAD").splitlines()
            self.assertTrue({"ios", "android", "catalog"}.issubset(self.lanes(paths)))


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.env = dict(
            GITHUB_REPOSITORY=REPO, GITHUB_REPOSITORY_OWNER="owner",
            GITHUB_ACTOR="owner", GITHUB_TRIGGERING_ACTOR="owner",
            GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF="refs/heads/main",
            GITHUB_SHA=SHA,
        )
        self.run = dict(
            id=3, run_attempt=2, head_sha=SHA, event="push", head_branch="main",
            status="completed", conclusion="success", path=guard.WORKFLOW, workflow_id=7,
            repository={"full_name": REPO}, head_repository={"full_name": REPO},
            triggering_actor={"login": "owner"},
            html_url="https://github.com/owner/recipeworkshop/actions/runs/3",
        )
        self.jobs = [
            dict(name=name, status="completed", conclusion="success")
            for name in sorted(guard.REQUIRED_JOBS)
        ]

    def test_owner_dispatch(self):
        self.assertEqual(guard.release_context(self.env, SHA), REPO)

    def test_context_rejections_including_nonowner_rerun(self):
        for key, value in (
            ("GITHUB_ACTOR", "other"), ("GITHUB_TRIGGERING_ACTOR", "other"),
            ("GITHUB_REF", "refs/heads/feature"), ("GITHUB_EVENT_NAME", "push"),
            ("GITHUB_SHA", "b" * 40), ("GITHUB_REPOSITORY_OWNER", "other"),
        ):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    guard.release_context(self.env | {key: value}, SHA)
        for sha in ("main", "abc", "A" * 40):
            with self.assertRaises(ValueError):
                guard.release_context(self.env, sha)

    def test_run_rejections_no_ancestor_or_manual_exceptions(self):
        self.assertTrue(guard.eligible(self.run, REPO, SHA, 7))
        for key, value in (
            ("head_sha", "b" * 40), ("event", "workflow_dispatch"),
            ("event", "pull_request"), ("head_branch", "feature"),
            ("status", "in_progress"), ("conclusion", "failure"),
            ("conclusion", "cancelled"), ("path", ".github/workflows/other.yml"),
            ("workflow_id", 8), ("repository", {"full_name": "fork/repo"}),
            ("head_repository", {"full_name": "fork/repo"}),
            ("triggering_actor", {"login": "not-owner"}), ("run_attempt", None),
        ):
            with self.subTest(key=key, value=value):
                self.assertFalse(guard.eligible(self.run | {key: value}, REPO, SHA, 7))

    def test_missing_skipped_failed_duplicate_jobs(self):
        self.assertTrue(guard.jobs_pass(self.jobs))
        for name in guard.REQUIRED_JOBS:
            for conclusion in ("skipped", "failure", "cancelled", "timed_out", None):
                jobs = copy.deepcopy(self.jobs)
                next(job for job in jobs if job["name"] == name)["conclusion"] = conclusion
                self.assertFalse(guard.jobs_pass(jobs))
            self.assertFalse(guard.jobs_pass([job for job in self.jobs if job["name"] != name]))
        self.assertFalse(guard.jobs_pass(self.jobs + [self.jobs[0]]))

    def test_legacy_ios_job_cannot_replace_matrix_destinations(self):
        legacy = [job for job in self.jobs if job["name"] not in IOS_JOBS.values()]
        legacy.append(dict(name="iOS", status="completed", conclusion="success"))
        self.assertFalse(guard.jobs_pass(legacy))
        for missing in IOS_JOBS.values():
            partial = [job for job in self.jobs if job["name"] != missing]
            self.assertFalse(guard.jobs_pass(partial + [legacy[-1]]))

    def test_api_contract_latest_attempt_only(self):
        calls = []

        def get(path):
            calls.append(path)
            if path.endswith("ci.yml"):
                return dict(id=7, path=guard.WORKFLOW, state="active")
            if "/runs?" in path:
                return {"workflow_runs": [self.run]}
            self.assertIn("/attempts/2/jobs", path)
            return {"total_count": len(self.jobs), "jobs": self.jobs}

        self.assertEqual(guard.verify(REPO, SHA, get), self.run["html_url"])
        self.assertIn(f"head_sha={SHA}", calls[1])

    def test_no_runs_and_truncated_evidence_fail_closed(self):
        for missing in (True, False):
            def get(path):
                if path.endswith("ci.yml"):
                    return dict(id=7, path=guard.WORKFLOW, state="active")
                if "/runs?" in path:
                    return {"workflow_runs": [] if missing else [self.run]}
                return {"total_count": 101, "jobs": self.jobs}
            with self.assertRaises(ValueError):
                guard.verify(REPO, SHA, get)


class NativeEvidenceTests(unittest.TestCase):
    def tree(self):
        return {"testNodes": [
            {"name": target, "nodeType": "Test Suite", "children": [
                {"name": method + "()", "nodeType": "Test Case", "result": "Passed",
                 "nodeIdentifierURL": f"test://com.apple.xcode/RecipeWorkshop/{target}/{method}()"}
                for method in methods
            ]} for target, methods in ios.REQUIRED.items()
        ]}

    def test_ios_requires_both_real_suites(self):
        self.assertEqual(sum(ios.check(self.tree()).values()), 3)
        for target in range(2):
            tree = self.tree()
            del tree["testNodes"][target]
            with self.assertRaises(ValueError):
                ios.check(tree)
        for result in ("Skipped", "Failed", None):
            tree = self.tree()
            tree["testNodes"][0]["children"][0]["result"] = result
            with self.assertRaises(ValueError):
                ios.check(tree)
        with self.assertRaises(ValueError):
            ios.check({"testNodes": []})
        tree = self.tree()
        tree["testNodes"][0]["children"].pop()
        with self.assertRaises(ValueError):
            ios.check(tree)

    def test_ios_requires_exact_case_not_substring(self):
        for suffix in ("Extra", "/other"):
            tree = self.tree()
            case = tree["testNodes"][0]["children"][0]
            case["nodeIdentifierURL"] = case["nodeIdentifierURL"].removesuffix("()") + suffix
            with self.assertRaises(ValueError):
                ios.check(tree)
        tree = self.tree()
        del tree["testNodes"][0]["children"][0]["nodeIdentifierURL"]
        with self.assertRaises(ValueError):
            ios.check(tree)


class TimingTests(unittest.TestCase):
    def test_exact_sha_comparison_and_duration(self):
        self.assertEqual(timings.seconds("2026-12-29T00:00:00Z", "2026-12-29T00:00:30Z"), 30)
        self.assertIsNone(timings.seconds(None, None))
        cold = {"sha": SHA}
        self.assertIn("cold", timings.compare(cold, cold.copy()))
        with self.assertRaises(ValueError):
            timings.compare(cold, {"sha": "b" * 40})

    def test_rejects_nonpush_and_invalid_selection_without_workflow_runs(self):
        with self.assertRaises(ValueError):
            timings.attempt(REPO, "main")
        for event in ("pull_request", "workflow_dispatch"):
            with self.assertRaises(ValueError):
                timings.attempt(REPO, "1:1", get=lambda _: {"event": event})

    def timing_jobs(self):
        return [
            dict(name=name, status="completed", conclusion="success", steps=[],
                 created_at="2026-12-29T00:00:00Z", started_at=start, completed_at=end)
            for name, start, end in (
                ("iOS iPhone", "2026-12-29T00:00:10Z", "2026-12-29T00:01:00Z"),
                ("iOS Duo", "2026-12-29T00:00:20Z", "2026-12-29T00:02:00Z"),
                ("Android", "2026-12-29T00:00:30Z", "2026-12-29T00:01:30Z"),
            )
        ]

    def timing_report(self, jobs):
        run = dict(event="push", head_branch="main", status="completed", conclusion="success",
                   path=".github/workflows/ci.yml", head_repository={"full_name": REPO},
                   head_sha=SHA, html_url="https://github.com/example/repo/actions/runs/1")
        def get(path):
            return {"total_count": len(jobs), "jobs": jobs} if "/jobs?" in path else run
        return timings.attempt(REPO, "1:1", get=get)

    def test_existing_attempt_per_lane_accounting(self):
        report = self.timing_report(self.timing_jobs())
        self.assertEqual(set(report["lanes"]), NATIVE_JOBS)
        self.assertEqual(report["native_wall_seconds"], 110)
        self.assertEqual(report["lanes"]["iOS Duo"]["duration_seconds"], 100)
        self.assertEqual(report["lanes"]["Android"]["queue_seconds"], 30)

    def test_native_destination_missing_failed_duplicate_or_legacy_is_rejected(self):
        for name in NATIVE_JOBS:
            jobs = self.timing_jobs()
            without = [job for job in jobs if job["name"] != name]
            duplicate = next(job for job in jobs if job["name"] == name)
            for candidate in (without, jobs + [duplicate]):
                with self.subTest(name=name, candidate=candidate):
                    with self.assertRaises(ValueError):
                        self.timing_report(candidate)
            for result in ("skipped", "failure", "cancelled", "timed_out"):
                candidate = copy.deepcopy(jobs)
                next(job for job in candidate if job["name"] == name)["conclusion"] = result
                with self.assertRaises(ValueError):
                    self.timing_report(candidate)
        legacy = self.timing_jobs()
        legacy[0]["name"] = "iOS"
        with self.assertRaises(ValueError):
            self.timing_report(legacy)


if __name__ == "__main__":
    unittest.main()
