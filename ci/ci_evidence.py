#!/usr/bin/env python3
"""Read-only CI evidence: real passes or positively proven hosted acquisition gaps."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

from job_contract import LANE_JOBS, REQUIRED_JOBS, RUNNER_GAP_JOBS, hosted_labels

WORKFLOW = ".github/workflows/ci.yml"
ACQUISITION_MESSAGE = (
    "The job was not acquired by Runner of type hosted even after multiple attempts"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def api(path):
    require(path == "user" or (path.startswith("repos/") and "://" not in path), "Unexpected API origin")
    return json.loads(subprocess.check_output(
        ["gh", "api", "--method", "GET", "-H", "Accept: application/vnd.github+json", path],
        text=True,
    ))


def repository(repo):
    require(isinstance(repo, str) and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo),
            "Invalid repository")
    return repo


def run_identity(run, repo, run_id, attempt):
    repository(repo)
    require(isinstance(run, dict), "Unverified run response")
    require(type(run_id) is int and run_id > 0 and type(attempt) is int and attempt > 0,
            "Invalid run/attempt")
    require(
        type(run.get("id")) is int and run["id"] == run_id
        and type(run.get("run_attempt")) is int and run["run_attempt"] == attempt
        and run.get("path") == WORKFLOW
        and run.get("repository", {}).get("full_name") == repo
        and re.fullmatch(r"[0-9a-f]{40}", run.get("head_sha", "")),
        "Unverified run identity, workflow, repository or SHA",
    )


def fetch_jobs(run, repo, get=api):
    run_identity(run, repo, run["id"], run["run_attempt"])
    payload = get(
        f"repos/{repo}/actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100"
    )
    require(isinstance(payload, dict), "Unverified jobs response")
    jobs = payload.get("jobs")
    require(isinstance(jobs, list) and type(payload.get("total_count")) is int
            and payload["total_count"] == len(jobs) <= 100, "Truncated/unverified job evidence")
    ids = set()
    for job in jobs:
        job_identity(job, run)
        require(job["id"] not in ids, "Duplicate job ID")
        ids.add(job["id"])
    return jobs


def job_identity(job, run):
    require(isinstance(job, dict), "Unverified job response")
    require(type(job.get("id")) is int and job["id"] > 0
            and type(job.get("run_id")) is int and job["run_id"] == run["id"]
            and type(job.get("run_attempt")) is int and job["run_attempt"] == run["run_attempt"]
            and job.get("head_sha") == run["head_sha"], "Wrong job/run/attempt/SHA")


def runner_unavailable(job, run, repo, get=api):
    """Return proof, never infer availability from an empty runner field alone."""
    run_identity(run, repo, run["id"], run["run_attempt"])
    job_identity(job, run)
    name = job["name"]
    require(name in RUNNER_GAP_JOBS, "Control jobs cannot use runner-gap exceptions")
    require(job.get("labels") == hosted_labels(name, run.get("event")),
            "Wrong event-specific hosted runner labels")
    require(job.get("status") == "completed" and job.get("conclusion") == "cancelled",
            "Only completed/cancelled acquisition gaps are recognized")
    require(job.get("steps") == [] and type(job.get("runner_id")) is int and job["runner_id"] == 0
            and job.get("runner_name") == "" and type(job.get("runner_group_id")) is int
            and job["runner_group_id"] == 0
            and job.get("runner_group_name") == "",
            "Job was picked up, used another runner, or has incomplete runner evidence")
    prefix = f"https://api.github.com/repos/{repo}/check-runs/"
    check_url = job.get("check_run_url", "")
    require(check_url.startswith(prefix) and re.fullmatch(r"[1-9][0-9]*", check_url[len(prefix):]),
            "Unexpected Check Run URL")
    check_id = int(check_url[len(prefix):])
    path = f"repos/{repo}/check-runs/{check_id}"
    check = get(path)
    require(isinstance(check, dict), "Unverified Check Run response")
    app = check.get("app")
    require(isinstance(app, dict) and isinstance(app.get("owner"), dict),
            "Unverified Check Run application")
    suite = check.get("check_suite")
    require(isinstance(suite, dict), "Unverified Check Run suite")
    html_url = f"https://github.com/{repo}/actions/runs/{run['id']}/job/{job['id']}"
    require(
        type(check.get("id")) is int and check["id"] == check_id and check.get("name") == name
        and check.get("head_sha") == run["head_sha"]
        and check.get("status") == "completed" and check.get("conclusion") == "cancelled"
        and job.get("html_url") == html_url
        and check.get("html_url") == html_url and check.get("details_url") == html_url
        and type(run.get("check_suite_id")) is int and run["check_suite_id"] > 0
        and type(suite.get("id")) is int and suite["id"] == run["check_suite_id"]
        and app.get("id") == 15368 and app.get("slug") == "github-actions"
        and app["owner"].get("login") == "github",
        "Check Run is not bound to this GitHub Actions job, suite and SHA",
    )
    output = check.get("output", {})
    require(isinstance(output, dict), "Unverified Check Run output")
    require(type(output.get("annotations_count")) is int and output["annotations_count"] == 1
            and output.get("annotations_url") == check_url + "/annotations",
            "Missing, ambiguous or truncated annotation evidence")
    annotations = get(path + "/annotations?per_page=100")
    require(isinstance(annotations, list) and len(annotations) == output["annotations_count"],
            "Truncated/unverified annotations")
    annotation = annotations[0]
    require(isinstance(annotation, dict), "Unverified annotation response")
    require(
        annotation.get("message") == ACQUISITION_MESSAGE
        and annotation.get("annotation_level") == "failure"
        and annotation.get("path") == ".github"
        and type(annotation.get("start_line")) is int and annotation["start_line"] == 1
        and type(annotation.get("end_line")) is int and annotation["end_line"] == 1
        and annotation.get("title") == "" and annotation.get("raw_details") == ""
        and annotation.get("blob_href") == f"https://github.com/{repo}/blob/{run['head_sha']}/.github",
        "No exact GitHub-hosted acquisition-failure annotation",
    )
    return {"job": name, "job_id": job["id"], "check_run_id": check_id,
            "url": html_url, "reason": ACQUISITION_MESSAGE}


def inspect_jobs(run, repo, jobs, required=REQUIRED_JOBS, get=api):
    """Coverage report, including blockers. This is not a release approval."""
    run_identity(run, repo, run["id"], run["run_attempt"])
    for job in jobs:
        job_identity(job, run)
    require(set(required) <= REQUIRED_JOBS, "Unknown required job contract")
    report = {
        "run_id": run["id"], "run_attempt": run["run_attempt"], "sha": run["head_sha"],
        "ci_url": f"https://github.com/{repo}/actions/runs/{run['id']}",
        "workflow_conclusion": run.get("conclusion"),
        "passed": [], "missing_coverage": [], "runner_unavailable": [], "blocked": [],
    }
    for name in sorted(required):
        matches = [job for job in jobs if job.get("name") == name]
        if len(matches) != 1:
            report["blocked"].append({"job": name, "reason": "Missing or duplicate required job"})
            continue
        job = matches[0]
        try:
            require(job.get("labels") == hosted_labels(name, run.get("event")),
                    "Wrong event-specific hosted runner labels")
        except ValueError as error:
            report["blocked"].append({"job": name, "reason": str(error)})
            continue
        if job.get("status") == "completed" and job.get("conclusion") == "success":
            report["passed"].append(name)
            continue
        try:
            proof = runner_unavailable(job, run, repo, get)
        except ValueError as error:
            report["blocked"].append({"job": name, "reason": str(error)})
        else:
            report["missing_coverage"].append(name)
            report["runner_unavailable"].append(proof)
    for job in jobs:
        if job.get("name") not in required and job.get("name") != "Release checks":
            # PR-routed-out jobs may have an unexpanded matrix name, but must be skipped.
            if not (job.get("status") == "completed" and job.get("conclusion") == "skipped"
                    and set(required) != REQUIRED_JOBS):
                report["blocked"].append({"job": "unexpected", "reason": "Unexpected non-skipped job"})
    report["coverage"] = "incomplete" if report["missing_coverage"] or report["blocked"] else "complete"
    return report


def require_admissible(report):
    require(not report["blocked"], "Blocking CI evidence: " + "; ".join(
        f"{item['job']}: {item['reason']}" for item in report["blocked"]
    ))
    return report


def aggregate(repo, run, needs, event, get=api):
    """Validate current CI producers; unlike release eligibility, excludes itself."""
    require(event in ("push", "pull_request") and run.get("event") == event,
            "Wrong CI event")
    require(set(needs) == {"checks", *LANE_JOBS}, "Missing or unknown needs")
    require(needs["checks"].get("result") == "success", "Routing/check tests must actually pass")
    flags = needs["checks"].get("outputs", {})
    require(all(flags.get(lane) in ("true", "false") for lane in LANE_JOBS),
            "Missing/unverified routing outputs")
    if event == "push":
        require(run.get("head_branch") == "main" and all(flags[lane] == "true" for lane in LANE_JOBS),
                "Main push must route every lane")
    required = {"Checks"}
    for lane, names in LANE_JOBS.items():
        result = needs[lane].get("result")
        if flags[lane] == "true":
            require(result in ("success", "failure", "cancelled", "abandoned"),
                    f"{lane}: skipped/missing/unknown result cannot be excused")
            required.update(names)
        else:
            require(result == "skipped", f"{lane}: routed-out result must be skipped")
    report = require_admissible(inspect_jobs(run, repo, fetch_jobs(run, repo, get), required, get))
    for lane, names in LANE_JOBS.items():
        if flags[lane] == "true":
            has_gap = bool(names.intersection(report["missing_coverage"]))
            require((needs[lane]["result"] == "success") != has_gap,
                    f"{lane}: needs result disagrees with verified job evidence")
    return report


def emit_report(report):
    for name in report["missing_coverage"]:
        message = f"{name}: verified hosted runner acquisition gap; MISSING COVERAGE, not a test pass."
        print(("::warning title=Hosted runner unavailable::" if os.environ.get("GITHUB_ACTIONS") == "true"
               else "WARNING: ") + message)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as output:
            output.write(
                f"\n### CI evidence — attempt {report['run_attempt']}\n"
                f"CI: {report['ci_url']} · SHA `{report['sha']}`\n\n"
                f"- Actual passes: {', '.join(report['passed']) or 'none'}\n"
                f"- Missing coverage (verified hosted acquisition gaps): "
                f"{', '.join(report['missing_coverage']) or 'none'}\n"
                "- CI eligibility does not replace protected-environment/admin approval.\n"
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("aggregate", "audit"))
    parser.add_argument("--repo")
    parser.add_argument("--run", type=int)
    parser.add_argument("--attempt", type=int)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.command == "aggregate":
        repo = repository(os.environ["GITHUB_REPOSITORY"])
        run_id = int(os.environ["GITHUB_RUN_ID"])
        attempt = int(os.environ["GITHUB_RUN_ATTEMPT"])
    else:
        repo, run_id, attempt = repository(args.repo), args.run, args.attempt
        require(type(run_id) is int and run_id > 0 and type(attempt) is int and attempt > 0,
                "Audit requires an explicit positive run and attempt")
    run = api(f"repos/{repo}/actions/runs/{run_id}/attempts/{attempt}")
    run_identity(run, repo, run_id, attempt)
    if args.command == "aggregate":
        event = os.environ["GITHUB_EVENT_NAME"]
        shas = {os.environ["GITHUB_SHA"]}
        if event == "pull_request":
            payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
            shas.add(payload["pull_request"]["head"]["sha"])
        require(run["head_sha"] in shas, "Current CI SHA does not match the selected attempt")
        report = aggregate(repo, run, json.loads(os.environ["RESULTS"]), event)
    else:
        report = inspect_jobs(run, repo, fetch_jobs(run, repo))
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    emit_report(report)
    require_admissible(report)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"CI evidence rejected: {error}") from None
