#!/usr/bin/env python3
"""Read existing Actions attempts; never dispatch/rerun a workflow or alter caches."""
import argparse
import datetime
import json
from pathlib import Path
import re
import subprocess

from job_contract import NATIVE_JOBS


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path], text=True))


def seconds(start, end):
    if not start or not end:
        return None
    parse = lambda value: datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    return (parse(end) - parse(start)).total_seconds()


def attempt(repo, selection, get=api):
    if not re.fullmatch(r"[1-9][0-9]*:[1-9][0-9]*", selection):
        raise ValueError("Select an immutable run-id:attempt")
    run_id, number = selection.split(":")
    prefix = f"repos/{repo}/actions/runs/{run_id}/attempts/{number}"
    run = get(prefix)
    if not (
        run.get("event") == "push" and run.get("head_branch") == "main"
        and run.get("status") == "completed" and run.get("conclusion") == "success"
        and run.get("path") == ".github/workflows/ci.yml"
        and run.get("head_repository", {}).get("full_name") == repo
    ):
        raise ValueError("Timings require a successful main push CI attempt in this repository")
    payload = get(prefix + "/jobs?per_page=100")
    jobs = payload["jobs"]
    if payload["total_count"] != len(jobs):
        raise ValueError("Truncated timing evidence")
    native = [job for job in jobs if job["name"] in NATIVE_JOBS]
    if len(native) != len(NATIVE_JOBS) or {job["name"] for job in native} != NATIVE_JOBS or any(
        job["status"] != "completed" or job["conclusion"] != "success" for job in native
    ):
        raise ValueError("iOS iPhone, iOS Duo and Android jobs must each actually pass")
    return {
        "selection": selection, "sha": run["head_sha"], "url": run["html_url"],
        "native_wall_seconds": seconds(
            min(job["started_at"] for job in native), max(job["completed_at"] for job in native)
        ),
        "lanes": {
            job["name"]: {
                "queue_seconds": seconds(job.get("created_at"), job.get("started_at")),
                "duration_seconds": seconds(job.get("started_at"), job.get("completed_at")),
                "steps": [
                    {"name": step["name"], "conclusion": step.get("conclusion"),
                     "duration_seconds": seconds(step.get("started_at"), step.get("completed_at"))}
                    for step in job.get("steps", [])
                ],
            } for job in jobs
        },
    }


def compare(cold, warm):
    if cold["sha"] != warm["sha"]:
        raise ValueError("Cold/warm samples must test the same immutable SHA")
    return {
        "cold": cold, "warm": warm,
        "cache_classification": "Owner must confirm miss/hit in the linked cache logs",
        "limits": "API step times include grouped script phases; no inferred boot/UI split",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--cold", required=True, help="Successful run-id:attempt with cache misses")
    parser.add_argument("--warm", required=True, help="Same-SHA successful run-id:attempt with cache hits")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", args.repo):
        parser.error("Invalid repository")
    report = compare(attempt(args.repo, args.cold), attempt(args.repo, args.warm))
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Timing evidence: {args.output}")
