#!/usr/bin/env python3
"""Use installed actionlint offline, or explicitly fetch one checksum-pinned binary in CI."""
import argparse
import hashlib
import io
from pathlib import Path
import subprocess
import tarfile
import tempfile
import urllib.request

VERSION = "1.7.12"
SHA256 = "8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8"
WORKFLOWS = (".github/workflows/ci.yml", ".github/workflows/testflight.yml")


def lint(binary):
    # Documented image label; actual availability is not established by this check.
    subprocess.run([
        str(binary), "-shellcheck=", "-ignore", 'label "xcode-27" is unknown', *WORKFLOWS
    ], check=True)
    for path in (
        "ci/ios-checks.sh", "ci/android-emulator.sh", "ci/xcodegen.sh",
        "app/ios/tools/testflight.sh",
    ):
        subprocess.run(["bash", "-n", path], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Linux x86_64 CI only")
    parser.add_argument("--actionlint", default="actionlint")
    args = parser.parse_args()
    if args.download:
        url = (
            f"https://github.com/rhysd/actionlint/releases/download/v{VERSION}/"
            f"actionlint_{VERSION}_linux_amd64.tar.gz"
        )
        data = urllib.request.urlopen(url, timeout=30).read()
        if hashlib.sha256(data).hexdigest() != SHA256:
            raise SystemExit("actionlint checksum mismatch")
        with tempfile.TemporaryDirectory(prefix="rw-actionlint-") as work:
            binary = Path(work) / "actionlint"
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                binary.write_bytes(archive.extractfile("actionlint").read())
            binary.chmod(0o755)
            lint(binary)
    else:
        lint(args.actionlint)
