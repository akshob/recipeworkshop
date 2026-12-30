#!/usr/bin/env python3
"""Accept only exact-SHA, successful, completed push CI on main, with every lane."""
import json
import os
import re
import subprocess
import sys

REQUIRED_JOBS = {
    "Checks", "iOS", "Android", "Catalog", "Website", "Worker", "Release checks"
}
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


def eligible(run, repo, sha, workflow_id):
    return (
        run.get("head_sha") == sha
        and run.get("event") == "push"
        and run.get("head_branch") == "main"
        and run.get("status") == "completed"
        and run.get("conclusion") == "success"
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


def jobs_pass(jobs):
    # A skipped/missing lane, duplicate name, cancelled job or partial rerun is not evidence.
    for name in REQUIRED_JOBS:
        matches = [job for job in jobs if job.get("name") == name]
        if len(matches) != 1 or not (
            matches[0].get("status") == "completed"
            and matches[0].get("conclusion") == "success"
        ):
            return False
    return True


def api(path):
    return json.loads(subprocess.check_output(
        ["gh", "api", "-H", "Accept: application/vnd.github+json", path], text=True
    ))


def verify(repo, sha, get=api):
    workflow = get(f"repos/{repo}/actions/workflows/ci.yml")
    if workflow.get("path") != WORKFLOW or workflow.get("state") != "active":
        raise ValueError("Expected active CI workflow is unavailable")
    runs = get(
        f"repos/{repo}/actions/workflows/{workflow['id']}/runs"
        f"?event=push&branch=main&status=success&head_sha={sha}&per_page=100"
    )
    for run in runs["workflow_runs"]:
        if not eligible(run, repo, sha, workflow["id"]):
            continue
        attempt = run["run_attempt"]
        jobs = get(
            f"repos/{repo}/actions/runs/{run['id']}/attempts/{attempt}/jobs?per_page=100"
        )
        if jobs.get("total_count") != len(jobs.get("jobs", [])):
            continue  # Never accept truncated evidence.
        if jobs_pass(jobs["jobs"]):
            return run["html_url"]
    raise ValueError("No exact successful main push CI with both native lanes and full checks")


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Usage: release-guard.py <full-sha>")
    sha = sys.argv[1]
    repo = release_context(os.environ, sha)
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if actual != sha:
        raise ValueError("Checkout is not the candidate SHA")
    print(f"Exact release CI: {verify(repo, sha)}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"Release refused: {error}") from None
