#!/usr/bin/env python3
"""Fail-safe PR routing. Every push to main runs the complete release suite."""
import json
import os
from pathlib import Path
import subprocess

LANES = ("ios", "android", "catalog", "website", "worker")


def route(paths, *, full=False):
    selected = set(LANES) if full else set()
    for path in paths:
        if path.startswith((".github/", "ci/")):
            selected.update(LANES)
        elif path.startswith(("app/ios/", "app/ios-core/")):
            selected.add("ios")
        elif path.startswith("app/android/"):
            selected.add("android")
        elif path.startswith("app/shared/"):
            selected.update(("ios", "android", "catalog"))
            if path == "app/shared/catalog.demo.json":
                selected.add("worker")
            if path in ("app/shared/export_catalog.py", "app/shared/requirements.txt"):
                selected.add("website")
        elif path.startswith("app/worker/"):
            selected.add("worker")
        elif path.startswith(("_posts/", "catalog/")) or path == "_includes/catalog-list.json":
            selected.update(("website", "catalog"))
        elif path.startswith("app/"):
            selected.update(("ios", "android", "catalog", "worker"))
        elif path.startswith(("_", "css/", "js/", "images/")) or path.endswith(
            (".html", ".md")
        ) or path in ("Gemfile", "Gemfile.lock", "CNAME", "robots.txt", "Makefile"):
            selected.add("website")
        else:
            # Unknown/new inputs must not silently bypass a required lane.
            selected.update(LANES)
    return {lane: lane in selected for lane in LANES}


def main():
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    kind = os.environ["GITHUB_EVENT_NAME"]
    if kind == "push" and os.environ["GITHUB_REF"] == "refs/heads/main":
        result = route([], full=True)
    elif kind == "pull_request":
        base = event["pull_request"]["base"]["sha"]
        head = os.environ["GITHUB_SHA"]  # The checked-out PR merge, not a mutable branch.
        try:
            changed = subprocess.check_output(
                ["git", "diff", "--name-only", "-z", "--no-renames", base, head, "--"]
            ).decode().rstrip("\0").split("\0")
            result = route([p for p in changed if p])
        except (subprocess.CalledProcessError, UnicodeError):
            result = route([], full=True)
    else:
        raise SystemExit("Unsupported CI event/ref")
    text = "".join(f"{key}={str(value).lower()}\n" for key, value in result.items())
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(text)
    print(text, end="")


if __name__ == "__main__":
    main()
