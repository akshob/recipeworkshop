#!/usr/bin/env python3
"""Check deterministic approved-post export and bundled seed parity; never publish."""
import json
from pathlib import Path
import subprocess
import sys

seed = Path("app/shared/catalog.json").read_bytes()
revision = json.loads(seed)["revision"]
command = [sys.executable, "app/shared/export_catalog.py", "--revision", str(revision)]
first = subprocess.check_output(command)
second = subprocess.check_output(command)
if first != second or json.loads(first) != json.loads(seed):
    raise SystemExit("Catalog export is nondeterministic or differs from bundled catalog.json")
print("Deterministic approved-post export matches the native seed")
