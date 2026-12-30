#!/usr/bin/env python3
"""Check publication independently of the snapshot bundled in a native release."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

parser = argparse.ArgumentParser(description=__doc__)
mode = parser.add_mutually_exclusive_group()
mode.add_argument('--published', action='store_true', help='Validate current posts without updating the last release seed')
mode.add_argument('--site', type=Path, help='Verify actual Jekyll feed against current posts')
args = parser.parse_args()
seed = Path("app/shared/catalog.json").read_bytes()
revision = json.loads(seed)["revision"]
if args.site:
    rendered = (args.site / 'catalog/v1/recipes.json').read_bytes()
    feed = json.loads(rendered)
    if len(rendered) > 2_000_000 or type(feed.get('revision')) is not int or feed['revision'] <= revision:
        raise SystemExit('Website feed exceeds the native limit or does not supersede the offline seed')
    revision = feed['revision']
command = [sys.executable, "app/shared/export_catalog.py", "--revision", str(revision)]
first = subprocess.check_output(command)
second = subprocess.check_output(command)
snapshot = json.loads(first)
if first != second or not snapshot['recipes']:
    raise SystemExit('Published catalog is empty or nondeterministic')
if args.site and snapshot != feed:
    raise SystemExit('Rendered website catalog differs from the published recipe posts')
if not args.published and not args.site and snapshot != json.loads(seed):
    raise SystemExit('Regenerate the bundled catalog from the published recipe posts before release')
print(f"Verified {len(snapshot['recipes'])} published recipes at revision {revision}")
