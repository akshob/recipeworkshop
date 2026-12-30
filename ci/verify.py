#!/usr/bin/env python3
"""Portable integration evidence only; never runs native builds or service operations."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--actionlint", required=True, help="Previously verified local binary")
    parser.add_argument("--site", type=Path, help="Existing offline Jekyll output (never changed)")
    parser.add_argument("--node-bin", type=Path, help="Optional installed Node 22 bin directory for Worker tests")
    args = parser.parse_args()
    checks = [
        ("helpers", [sys.executable, "-m", "unittest", "discover", "-s", "ci", "-p", "test_*.py", "-v"]),
        ("catalog", [sys.executable, "-m", "unittest", "discover", "-s", "app/shared", "-v"]),
        ("catalog-parity", [sys.executable, "ci/catalog-check.py"]),
        ("android-smoke-host", [sys.executable, "-m", "unittest", "discover", "-s", "app/android/smoke", "-v"]),
        ("workflow-and-shell-syntax", [sys.executable, "ci/workflow-lint.py", "--actionlint", args.actionlint]),
    ]
    if args.site:
        checks.append(("site", [sys.executable, "ci/check-site.py", str(args.site)]))
    if args.node_bin:
        checks.append(("worker", [str(args.node_bin / "npm"), "--prefix", "app/worker", "test"]))
    args.evidence.mkdir(parents=True, exist_ok=True)
    results = []
    for name, command in checks:
        env = os.environ.copy()
        env["CI"] = "1"
        env["WRANGLER_SEND_METRICS"] = "false"
        if args.node_bin:
            env["PATH"] = str(args.node_bin) + os.pathsep + env.get("PATH", "")
        completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, env=env)
        (args.evidence / f"{name}.log").write_text(completed.stdout + completed.stderr)
        results.append({"name": name, "argv": command, "exit_code": completed.returncode,
                        "evidence": str(args.evidence / f"{name}.log")})
        print(f"{name}: {'PASS' if completed.returncode == 0 else 'FAIL'}")
    inputs = [
        path for directory in (ROOT / "ci", ROOT / ".github/workflows", ROOT / "app/ios/tools")
        for path in directory.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    ]
    report = {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "checks": results,
        "inputs_sha256": {str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
                          for path in inputs},
        "not_run": ["native builds/tests", "Apple authentication/signing/upload",
                    "GitHub workflow runs", "deployment/provisioning"],
    }
    (args.evidence / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Evidence: {args.evidence / 'report.json'}")
    return int(any(result["exit_code"] for result in results))


if __name__ == "__main__":
    sys.exit(main())
