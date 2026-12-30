import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from job_contract import (
    HOSTED_LABELS, IOS_JOBS, NATIVE_JOBS, REQUIRED_JOBS, RUNNER_GAP_JOBS,
    hosted_labels,
)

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
evidence = load("ci_evidence")
SHA = "a" * 40
REPO = "owner/recipeworkshop"


class EvidenceAPI:
    """Synthetic GitHub API evidence; no authentication, jobs or hosted writes."""
    def __init__(self, event="push"):
        self.run = dict(
            id=3, run_attempt=2, head_sha=SHA, event=event,
            head_branch="main" if event == "push" else "feature",
            status="completed", conclusion="success", path=evidence.WORKFLOW, workflow_id=7,
            repository={"full_name": REPO}, head_repository={"full_name": REPO},
            triggering_actor={"login": "owner"}, check_suite_id=9,
            html_url=f"https://github.com/{REPO}/actions/runs/3",
        )
        self.jobs = []
        self.checks = {}
        self.annotations = {}
        self.overrides = {}
        self.calls = []
        for job_id, name in enumerate(sorted(REQUIRED_JOBS), 100):
            check_url = f"https://api.github.com/repos/{REPO}/check-runs/{job_id}"
            html_url = f"https://github.com/{REPO}/actions/runs/3/job/{job_id}"
            self.jobs.append(dict(
                id=job_id, name=name, status="completed", conclusion="success",
                run_id=3, run_attempt=2, head_sha=SHA, html_url=html_url,
                check_run_url=check_url, labels=hosted_labels(name, event),
                runner_id=1, runner_name="GitHub Actions 1", runner_group_id=0,
                runner_group_name="GitHub Actions", steps=[{"name": "Run tests"}],
            ))
            self.checks[job_id] = dict(
                id=job_id, name=name, status="completed", conclusion="cancelled",
                head_sha=SHA, html_url=html_url, details_url=html_url, check_suite={"id": 9},
                app={"id": 15368, "slug": "github-actions", "owner": {"login": "github"}},
                output={"annotations_count": 1, "annotations_url": check_url + "/annotations"},
            )
            self.annotations[job_id] = [dict(
                path=".github", start_line=1, end_line=1, annotation_level="failure",
                title="", message=evidence.ACQUISITION_MESSAGE, raw_details="",
                blob_href=f"https://github.com/{REPO}/blob/{SHA}/.github",
            )]

    def job(self, name):
        return next(job for job in self.jobs if job["name"] == name)

    def gap(self, name):
        job = self.job(name)
        job.update(status="completed", conclusion="cancelled", steps=[], runner_id=0,
                   runner_name="", runner_group_id=0, runner_group_name="")
        return job

    def __call__(self, path):
        self.calls.append(path)
        if path in self.overrides:
            response = self.overrides[path]
            if isinstance(response, Exception):
                raise response
            return copy.deepcopy(response)
        if path == f"repos/{REPO}/actions/workflows/ci.yml":
            return dict(id=7, path=evidence.WORKFLOW, state="active")
        if path.startswith(f"repos/{REPO}/actions/workflows/7/runs?"):
            return {"total_count": 1, "workflow_runs": [copy.deepcopy(self.run)]}
        if path == f"repos/{REPO}/actions/runs/3":
            return copy.deepcopy(self.run)
        if path == f"repos/{REPO}/actions/runs/3/attempts/2/jobs?per_page=100":
            return {"total_count": len(self.jobs), "jobs": copy.deepcopy(self.jobs)}
        prefix = f"repos/{REPO}/check-runs/"
        if path.startswith(prefix):
            check_id = int(path[len(prefix):].split("/")[0])
            if path.endswith("/annotations?per_page=100"):
                return copy.deepcopy(self.annotations[check_id])
            return copy.deepcopy(self.checks[check_id])
        raise AssertionError(f"Unexpected synthetic API read: {path}")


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
        for path in ("_posts/recipe.md", "catalog/v1/recipes.json", "_includes/catalog-list.json"):
            self.assertEqual(self.lanes([path]), {"website", "catalog"})
        self.assertIn("website", self.lanes(["app/shared/export_catalog.py"]))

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
        self.api = EvidenceAPI()
        self.run = self.api.run
        self.jobs = self.api.jobs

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
        self.assertEqual(guard.verify(REPO, SHA, self.api), self.run["html_url"])
        self.assertIn(f"head_sha={SHA}", self.api.calls[1])
        self.assertIn("status=completed", self.api.calls[1])
        self.assertIn(f"repos/{REPO}/actions/runs/3/attempts/2/jobs?per_page=100", self.api.calls)

    def test_no_runs_and_truncated_evidence_fail_closed(self):
        runs_path = (
            f"repos/{REPO}/actions/workflows/7/runs"
            f"?event=push&branch=main&status=completed&head_sha={SHA}&per_page=100"
        )
        jobs_path = f"repos/{REPO}/actions/runs/3/attempts/2/jobs?per_page=100"
        for path, response in (
            (runs_path, {"total_count": 0, "workflow_runs": []}),
            (runs_path, {"total_count": 101, "workflow_runs": [self.run]}),
            (jobs_path, {"total_count": 101, "jobs": self.jobs}),
        ):
            api = EvidenceAPI()
            api.overrides[path] = response
            with self.assertRaises(ValueError):
                guard.verify(REPO, SHA, api)

    def test_completed_runner_gaps_need_not_have_overall_success(self):
        for conclusion in ("success", "failure", "cancelled", "abandoned"):
            api = EvidenceAPI()
            api.run["conclusion"] = conclusion
            for name in IOS_JOBS.values():
                api.gap(name)
            report = guard.verify_report(REPO, SHA, api)
            self.assertEqual(report["ci_eligibility"], "eligible_with_runner_gaps")
            self.assertEqual(report["release_approval"], "not_assessed")
            self.assertEqual(set(report["missing_coverage"]), set(IOS_JOBS.values()))
            self.assertFalse(guard.jobs_pass(api.jobs))
            self.assertIn("Release checks", report["passed"])
            with patch.object(guard, "emit_report") as warning:
                self.assertEqual(guard.verify(REPO, SHA, api), api.run["html_url"])
                warning.assert_called_once()

    def test_only_declared_execution_lanes_can_have_proven_acquisition_gaps(self):
        for name in RUNNER_GAP_JOBS:
            api = EvidenceAPI()
            api.run["conclusion"] = "failure"
            api.gap(name)
            report = guard.verify_report(REPO, SHA, api)
            self.assertEqual(report["missing_coverage"], [name])

    def test_no_actual_failure_or_manual_cancellation_exception(self):
        for name in REQUIRED_JOBS:
            api = EvidenceAPI()
            api.run["conclusion"] = "failure"
            api.gap("Catalog")
            job = api.job(name)
            job.update(conclusion="failure")
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    guard.verify_report(REPO, SHA, api)
        for name in ("Checks", "Release checks"):
            api = EvidenceAPI()
            api.gap(name)
            with self.assertRaises(ValueError):
                guard.verify_report(REPO, SHA, api)
        for conclusion in ("failure", "cancelled", "abandoned", "timed_out", "startup_failure"):
            api = EvidenceAPI()
            api.run["conclusion"] = conclusion
            with self.assertRaises(ValueError):
                guard.verify_report(REPO, SHA, api)

    def test_current_attempt_changes_are_not_historical_exceptions(self):
        api = EvidenceAPI()
        initial = api.run.copy()
        api.overrides[f"repos/{REPO}/actions/runs/3"] = initial | {
            "run_attempt": 3, "status": "in_progress", "conclusion": None
        }
        with self.assertRaises(ValueError):
            guard.verify_report(REPO, SHA, api)
        api = EvidenceAPI()
        reads = 0
        def get(path):
            nonlocal reads
            result = api(path)
            if path == f"repos/{REPO}/actions/runs/3":
                reads += 1
                if reads == 2:
                    result["run_attempt"] = 3
            return result
        with self.assertRaises(ValueError):
            guard.verify_report(REPO, SHA, get)

    def test_main_ios_rejects_old_xcode_evidence_but_preserves_proven_ubuntu_gaps(self):
        for name in IOS_JOBS.values():
            api = EvidenceAPI()
            api.gap(name)["labels"] = ["xcode-27"]
            with self.assertRaises(ValueError):
                guard.verify_report(REPO, SHA, api)
            self.assertFalse(any("/check-runs/" in path for path in api.calls))
            api = EvidenceAPI()
            api.gap(name)
            report = guard.verify_report(REPO, SHA, api)
            self.assertEqual(report["missing_coverage"], [name])
            self.assertNotIn(name, report["passed"])
            api = EvidenceAPI()
            api.job(name)["labels"] = ["xcode-27"]
            with self.assertRaises(ValueError):
                guard.verify_report(REPO, SHA, api)


class HostedEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.api = EvidenceAPI()
        self.job = self.api.gap("Catalog")
        self.check = self.api.checks[self.job["id"]]
        self.annotation = self.api.annotations[self.job["id"]][0]

    def proof(self):
        return evidence.runner_unavailable(self.job, self.api.run, REPO, self.api)

    def test_exact_positive_hosted_acquisition_proof(self):
        proof = self.proof()
        self.assertEqual(proof["job"], "Catalog")
        report = guard.verify_report(REPO, SHA, self.api)
        self.assertEqual(report["coverage"], "incomplete")
        self.assertEqual(report["missing_coverage"], ["Catalog"])
        self.assertNotIn("Catalog", report["passed"])

    def test_ios_runner_labels_and_gap_policy_are_event_specific(self):
        for name in IOS_JOBS.values():
            self.assertEqual(hosted_labels(name, "push"), ["ubuntu-24.04"])
            self.assertEqual(hosted_labels(name, "pull_request"), ["xcode-27"])
            for event, wrong in (("push", ["xcode-27"]), ("pull_request", ["ubuntu-24.04"])):
                api = EvidenceAPI(event=event)
                job = api.gap(name)
                self.assertEqual(evidence.runner_unavailable(job, api.run, REPO, api)["job"], name)
                job["labels"] = wrong
                with self.assertRaisesRegex(ValueError, "event-specific"):
                    evidence.runner_unavailable(job, api.run, REPO, api)
        for event in ("workflow_dispatch", "", None):
            with self.assertRaises(ValueError):
                hosted_labels("iOS Duo", event)

    def test_successful_jobs_also_need_correct_main_and_pr_runner_labels(self):
        for event, expected, wrong in (
            ("push", ["ubuntu-24.04"], ["xcode-27"]),
            ("pull_request", ["xcode-27"], ["ubuntu-24.04"]),
        ):
            api = EvidenceAPI(event=event)
            self.assertEqual(api.job("iOS Duo")["labels"], expected)
            report = evidence.inspect_jobs(api.run, REPO, api.jobs, get=api)
            self.assertEqual(report["blocked"], [])
            api.job("iOS Duo")["labels"] = wrong
            report = evidence.inspect_jobs(api.run, REPO, api.jobs, get=api)
            self.assertEqual([item["job"] for item in report["blocked"]], ["iOS Duo"])

    def test_never_infer_gap_from_absent_runner_or_loose_message(self):
        for message in (
            "", "The operation was canceled.", "Hosted runner unavailable",
            evidence.ACQUISITION_MESSAGE + "\nTests also failed",
            evidence.ACQUISITION_MESSAGE.lower(),
        ):
            self.annotation["message"] = message
            with self.assertRaises(ValueError):
                self.proof()

    def test_pickup_steps_wrong_labels_and_non_cancelled_states_rejected(self):
        original = self.job.copy()
        for key, value in (
            ("runner_id", 1), ("runner_id", False), ("runner_name", "GitHub Actions 1"),
            ("runner_group_id", 1), ("runner_group_id", False), ("runner_group_name", "GitHub Actions"),
            ("steps", [{"name": "Set up job"}]), ("steps", None),
            ("labels", ["self-hosted"]), ("labels", ["xcode-27", "self-hosted"]),
            ("labels", []), ("status", "queued"), ("status", "in_progress"),
            ("conclusion", "failure"), ("conclusion", "timed_out"), ("conclusion", "skipped"),
            ("conclusion", None),
        ):
            self.job.update(original)
            self.job[key] = value
            with self.subTest(key=key, value=value):
                with self.assertRaises(ValueError):
                    self.proof()

    def test_wrong_job_context_and_check_binding_rejected(self):
        for field, value in (("run_id", 4), ("run_attempt", 1), ("head_sha", "b" * 40)):
            original = self.job[field]
            self.job[field] = value
            with self.assertRaises(ValueError):
                self.proof()
            self.job[field] = original
        original = copy.deepcopy(self.check)
        for key, value in (
            ("id", 1), ("name", "iOS iPhone"), ("head_sha", "b" * 40),
            ("status", "in_progress"), ("conclusion", "failure"), ("check_suite", {"id": 10}),
            ("html_url", "https://example.invalid"), ("details_url", "https://example.invalid"),
            ("app", {"id": 2, "slug": "github-actions", "owner": {"login": "github"}}),
            ("app", {"id": 15368, "slug": "other", "owner": {"login": "github"}}),
            ("app", {"id": 15368, "slug": "github-actions", "owner": {"login": "other"}}),
        ):
            self.check.clear()
            self.check.update(copy.deepcopy(original))
            self.check[key] = value
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    self.proof()

    def test_untrusted_urls_and_truncated_or_ambiguous_annotations_rejected(self):
        original_url = self.job["check_run_url"]
        for url in (
            original_url.replace("api.github.com", "example.invalid"),
            original_url.replace(REPO, "fork/repo"), original_url + "?redirect=yes",
        ):
            self.job["check_run_url"] = url
            with self.assertRaises(ValueError):
                self.proof()
        self.job["check_run_url"] = original_url
        for count, values in ((0, []), (1, []), (2, [self.annotation]), (101, [self.annotation] * 100)):
            self.check["output"]["annotations_count"] = count
            self.api.annotations[self.job["id"]] = values
            with self.assertRaises(ValueError):
                self.proof()
        self.check["output"]["annotations_count"] = 1
        self.api.annotations[self.job["id"]] = [self.annotation]
        self.check["output"]["annotations_url"] = "https://example.invalid"
        with self.assertRaises(ValueError):
            self.proof()

    def test_annotation_provenance_fields_and_api_errors_fail_closed(self):
        original = self.annotation.copy()
        for key, value in (
            ("path", ".github/workflows/ci.yml"), ("annotation_level", "warning"),
            ("start_line", 2), ("start_line", True), ("title", "test"), ("raw_details", "other failure"),
            ("blob_href", "https://example.invalid"),
        ):
            self.annotation.clear()
            self.annotation.update(original)
            self.annotation[key] = value
            with self.assertRaises(ValueError):
                self.proof()
        self.annotation.clear()
        self.annotation.update(original)
        path = f"repos/{REPO}/check-runs/{self.job['id']}"
        self.api.overrides[path] = subprocess.CalledProcessError(1, ["gh", "api"])
        with self.assertRaises(subprocess.CalledProcessError):
            guard.verify_report(REPO, SHA, self.api)

    def test_jobs_wrong_attempt_duplicate_or_unverified_count_rejected(self):
        path = f"repos/{REPO}/actions/runs/3/attempts/2/jobs?per_page=100"
        for values, count in (
            (self.api.jobs, 101), (self.api.jobs, None),
            (self.api.jobs + [self.api.jobs[0]], len(self.api.jobs) + 1),
        ):
            self.api.overrides[path] = {"jobs": values, "total_count": count}
            with self.assertRaises(ValueError):
                evidence.fetch_jobs(self.api.run, REPO, self.api)

    def test_api_uses_only_get_and_never_untrusted_origins(self):
        with patch.object(evidence.subprocess, "check_output", return_value='{"data":[]}') as read:
            evidence.api(f"repos/{REPO}/check-runs/1")
            args = read.call_args.args[0]
            self.assertEqual(args[args.index("--method") + 1], "GET")
            evidence.api("user")
            with self.assertRaises(ValueError):
                evidence.api("user/keys")
            with self.assertRaises(ValueError):
                evidence.api("https://example.invalid/repos/owner/repo")
            self.assertEqual(read.call_count, 2)

    def test_missing_coverage_warning_and_summary_do_not_claim_a_pass(self):
        report = guard.verify_report(REPO, SHA, self.api)
        with tempfile.TemporaryDirectory() as work:
            summary = Path(work) / "summary.md"
            with patch.dict(os.environ, {"GITHUB_ACTIONS": "true", "GITHUB_STEP_SUMMARY": str(summary)}):
                with patch("builtins.print") as warning:
                    evidence.emit_report(report)
            self.assertIn("::warning", warning.call_args.args[0])
            self.assertIn("MISSING COVERAGE, not a test pass", warning.call_args.args[0])
            self.assertIn("Missing coverage", summary.read_text())
            self.assertIn("does not replace protected-environment/admin approval", summary.read_text())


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

    def test_verified_acquisition_gap_is_still_not_timing_acceptance(self):
        jobs = self.timing_jobs()
        jobs[0].update(conclusion="cancelled", runner_id=0, runner_name="", steps=[],
                       annotation=evidence.ACQUISITION_MESSAGE)
        with self.assertRaises(ValueError):
            self.timing_report(jobs)


if __name__ == "__main__":
    unittest.main()
