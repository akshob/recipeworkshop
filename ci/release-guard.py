#!/usr/bin/env python3
"""Exact main-push CI eligibility; only proven hosted acquisition gaps are nonblocking."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

from job_contract import REQUIRED_JOBS
from ci_evidence import api, emit_report, fetch_jobs, inspect_jobs, repository

WORKFLOW = ".github/workflows/ci.yml"


def release_context(env, sha):
    repo = env.get("GITHUB_REPOSITORY", "")
    owner = env.get("GITHUB_REPOSITORY_OWNER", "")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Invalid repository")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Candidate must be a full immutable SHA")
    if not (
        env.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and env.get("GITHUB_REF") == "refs/heads/main"
        and env.get("GITHUB_SHA") == sha
        and repo.split("/")[0] == owner
        and env.get("GITHUB_ACTOR") == owner
        and env.get("GITHUB_TRIGGERING_ACTOR") == owner
    ):
        raise ValueError("Only the owner may dispatch/re-run a main release")
    return repo


def candidate(run, repo, sha, workflow_id):
    """Trusted completed candidate identity, not proof of CI eligibility."""
    return (
        run.get("head_sha") == sha
        and run.get("event") == "push"
        and run.get("head_branch") == "main"
        and run.get("status") == "completed"
        and run.get("conclusion") in ("success", "failure", "cancelled", "abandoned")
        and run.get("path") == WORKFLOW
        and run.get("workflow_id") == workflow_id
        and run.get("repository", {}).get("full_name") == repo
        and run.get("head_repository", {}).get("full_name") == repo
        and type(run.get("run_attempt")) is int
        and run["run_attempt"] >= 1
        and (
            run["run_attempt"] == 1
            or run.get("triggering_actor", {}).get("login") == repo.split("/")[0]
        )
    )


def eligible(run, repo, sha, workflow_id):
    """Legacy strict successful-run predicate; verify_report performs the full gate."""
    return candidate(run, repo, sha, workflow_id) and run.get("conclusion") == "success"


def jobs_pass(jobs):
    """Strict all-pass coverage, not the runner-gap eligibility policy."""
    # A skipped/missing lane, duplicate name, cancelled job or partial rerun is not evidence.
    for name in REQUIRED_JOBS:
        matches = [job for job in jobs if job.get("name") == name]
        if len(matches) != 1 or not (
            matches[0].get("status") == "completed"
            and matches[0].get("conclusion") == "success"
        ):
            return False
    return True


def verify_report(repo, sha, get=api):
    """Return CI coverage/eligibility evidence, never signing/admin approval."""
    repository(repo)
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Candidate must be a full immutable SHA")
    workflow = get(f"repos/{repo}/actions/workflows/ci.yml")
    if workflow.get("path") != WORKFLOW or workflow.get("state") != "active":
        raise ValueError("Expected active CI workflow is unavailable")
    runs = get(
        f"repos/{repo}/actions/workflows/{workflow['id']}/runs"
        f"?event=push&branch=main&status=completed&head_sha={sha}&per_page=100"
    )
    if not (isinstance(runs.get("workflow_runs"), list) and type(runs.get("total_count")) is int
            and runs["total_count"] == len(runs["workflow_runs"]) <= 100):
        raise ValueError("Truncated/unverified CI run list")
    blockers = []
    for listed in runs["workflow_runs"]:
        if not candidate(listed, repo, sha, workflow["id"]):
            continue
        # A historical attempt must not stand in for the current attempt, including a live rerun.
        path = f"repos/{repo}/actions/runs/{listed['id']}"
        run = get(path)
        if not candidate(run, repo, sha, workflow["id"]) or (
            run.get("id") != listed["id"] or run["run_attempt"] != listed["run_attempt"]
        ):
            continue
        report = inspect_jobs(run, repo, fetch_jobs(run, repo, get), get=get)
        if report["blocked"]:
            blockers.extend(f"{item['job']}: {item['reason']}" for item in report["blocked"])
            continue
        if run["conclusion"] != "success" and not report["missing_coverage"]:
            blockers.append("Non-successful run has no positively verified runner gaps")
            continue
        latest = get(path)
        if not candidate(latest, repo, sha, workflow["id"]) or any(
            latest.get(field) != run.get(field)
            for field in ("id", "run_attempt", "head_sha", "status", "conclusion", "check_suite_id")
        ):
            continue
        report["ci_eligibility"] = (
            "eligible_with_runner_gaps" if report["missing_coverage"] else "eligible_all_passed"
        )
        report["release_approval"] = "not_assessed"
        return report
    detail = "; ".join(blockers) or "No matching completed candidate"
    raise ValueError(f"No exact admissible main push CI: {detail}")


def verify(repo, sha, get=api):
    """Backward-compatible CI URL interface; warns loudly about any missing coverage."""
    report = verify_report(repo, sha, get)
    if report["missing_coverage"]:
        emit_report(report)
    return report["ci_url"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sha")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    sha = args.sha
    repo = release_context(os.environ, sha)
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if actual != sha:
        raise ValueError("Checkout is not the candidate SHA")
    report = verify_report(repo, sha)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    emit_report(report)
    print(f"Exact release CI: {report['ci_url']} ({report['ci_eligibility']})")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Release refused: {error}") from None
