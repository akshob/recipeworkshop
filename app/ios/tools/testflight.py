#!/usr/bin/env python3
"""Unsigned local preflight; separately gated cloud export, inspection and upload."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[3]
IOS = ROOT / "app/ios"
CATALOG = ROOT / "app/shared/catalog.json"
sys.path.insert(0, str(ROOT / "ci"))


def run(*args, **kwargs):
    kwargs.setdefault("env", validation_env())
    return subprocess.run([str(arg) for arg in args], check=True, **kwargs)


def text(*args):
    return subprocess.check_output([str(arg) for arg in args], text=True, env=validation_env()).strip()


def validation_env():
    return {k: v for k, v in os.environ.items()
            if k not in ("ASC_KEY_P8", "GH_TOKEN", "GITHUB_TOKEN", "ASC_KEY_PATH")}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_plist(path):
    return plistlib.loads(Path(path).read_bytes())


def parse_release_seed(payload):
    """Reject ambiguous JSON, nonrelease envelopes and reserved fixture markers."""
    require(isinstance(payload, bytes) and 0 < len(payload) <= 2_000_000,
            "Release catalog must be a nonempty UTF-8 snapshot within the app size limit")

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "Duplicate JSON key in release catalog")
            result[key] = value
        return result

    def invalid_constant(_):
        raise ValueError("Nonstandard JSON constant in release catalog")

    seed = json.loads(payload.decode("utf-8"), object_pairs_hook=unique_object,
                      parse_constant=invalid_constant)
    require(isinstance(seed, dict) and set(seed) == {"version", "revision", "recipes"},
            "Unexpected release catalog fields")
    require(type(seed["version"]) is int and seed["version"] == 1
            and type(seed["revision"]) is int and seed["revision"] > 0,
            "Invalid release catalog version or revision")
    require(isinstance(seed["recipes"], list) and bool(seed["recipes"]),
            "Release catalog must contain published recipes")
    ids = set()
    for recipe in seed["recipes"]:
        require(isinstance(recipe, dict) and isinstance(recipe.get("id"), str)
                and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", recipe["id"]),
                "Invalid release recipe ID")
        require(recipe["id"] not in ids, "Duplicate release recipe ID")
        ids.add(recipe["id"])

    def no_fixture_markers(value):
        if isinstance(value, str):
            require(
                not re.search(r"(?<![a-z0-9])(?:demo|synthetic)(?![a-z0-9])", value, re.I)
                and not any(marker in value.casefold() for marker in (
                    "recipeworkshop_ui_test_", "--ui-testing", "not approved recipes",
                    "not approved for publication",
                )),
                "Demo/test marker in release catalog",
            )
        elif isinstance(value, dict):
            for key, item in value.items():
                no_fixture_markers(key)
                no_fixture_markers(item)
        elif isinstance(value, list):
            for item in value:
                no_fixture_markers(item)

    no_fixture_markers(seed)
    return seed


def export_release_seed(revision):
    """Use this interpreter/dependencies, the checkout's exporter and current posts."""
    try:
        return subprocess.check_output(
            [sys.executable, str(ROOT / "app/shared/export_catalog.py"), "--revision", str(revision)],
            cwd=ROOT, env=validation_env(), stderr=subprocess.PIPE, timeout=60,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise ValueError(
            "Published-post export failed; install app/shared/requirements.txt with this Python "
            "and check export_catalog.py --revision N"
        ) from None


def release_seed(catalog=None):
    """Prove byte-exact, nonempty deterministic export parity; never rewrite a seed."""
    payload = Path(catalog if catalog is not None else CATALOG).read_bytes()
    seed = parse_release_seed(payload)
    first = export_release_seed(seed["revision"])
    second = export_release_seed(seed["revision"])
    require(first == second, "Published-post catalog export is not deterministic")
    require(payload == first,
            "Release seed differs from the current published-post export at its revision")
    return payload


def check_app(app, expected, catalog=None):
    app = Path(app)
    info = read_plist(app / "Info.plist")
    for field, key in (
        ("CFBundleIdentifier", "bundle_id"), ("CFBundleVersion", "build"),
        ("CFBundleShortVersionString", "version"),
    ):
        require(info.get(field) == expected[key], f"Unexpected {field}")
    require(info.get("CFBundlePackageType") == "APPL", "Expected an application")
    require(info.get("ITSAppUsesNonExemptEncryption") is False, "Export compliance changed")
    bundled = (app / "catalog.json").read_bytes()
    require(bundled == release_seed(catalog), "Bundled catalog differs from the proven source seed")
    for path in app.rglob("*"):
        require(not path.is_symlink(), "Unexpected symlink in application")
        # The current resource contract ships exactly one JSON/catalog snapshot.
        if "catalog" in path.name.casefold() or ".json" in path.name.casefold():
            require(path == app / "catalog.json" and path.is_file(),
                    "Extra JSON/catalog snapshot in application")
        require(
            "demo" not in path.name.lower()
            and path.suffix not in (".xctest", ".xcarchive", ".p8"),
            "Demo, test or credential material in application",
        )
    require(info.get("CFBundleExecutable") == "RecipeWorkshop", "Unexpected executable name")
    executable = app / "RecipeWorkshop"
    require(executable.is_file() and os.access(executable, os.X_OK), "Missing/nonexecutable app binary")
    icons = info.get("CFBundleIcons", {}).get("CFBundlePrimaryIcon", {})
    require(icons.get("CFBundleIconName") == "AppIcon"
            and bool(icons.get("CFBundleIconFiles")), "AppIcon is not configured")
    require((app / "Assets.car").is_file() and (app / "Assets.car").stat().st_size > 0,
            "Missing compiled asset catalog")
    for icon in icons["CFBundleIconFiles"]:
        require(any(app.glob(f"{icon}*.png")), "Missing compiled AppIcon image")
    # Test-only launch switches must be compiled out, not merely unused.
    binary = executable.read_bytes()
    require(binary[:4] in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf"),
            "Expected a device Mach-O executable")
    for marker in (
        b"--demo-catalog", b"catalog.demo.json", b"--ui-testing",
        b"RECIPEWORKSHOP_UI_TEST_CATALOG", b"RECIPEWORKSHOP_UI_TEST_SESSION",
    ):
        require(marker not in binary, "Debug/test hook in release executable")
    return info


def metadata(work):
    data = json.loads((work / "candidate.json").read_text())
    if data["source_kind"] == "unsigned-snapshot":
        require(data["sha"] is None, "Unsigned snapshots must not claim a commit SHA")
    else:
        require(data["source_kind"] == "git"
                and re.fullmatch(r"[0-9a-f]{40}", data["sha"]), "Unknown source provenance")
        require(data["sha"] == text("git", "-C", ROOT, "rev-parse", "HEAD"), "Candidate SHA changed")
    require(
        data["catalog_sha256"] == hashlib.sha256(CATALOG.read_bytes()).hexdigest(),
        "Candidate catalog changed",
    )
    return data


def version():
    match = re.search(r'^\s+MARKETING_VERSION:\s*"([0-9.]+)"\s*$', (IOS / "project.yml").read_text(), re.M)
    require(match is not None, "Cannot read marketing version")
    return match[1]


def build_number(env):
    run_number = int(env["GITHUB_RUN_NUMBER"])
    attempt = int(env["GITHUB_RUN_ATTEMPT"])
    require(1 <= run_number <= 999899 and 1 <= attempt <= 99, "Build number overflow")
    return f"{run_number // 100 + 1}.{run_number % 100}.{attempt}"


def archive(args):
    # No Apple auth, keychain access, signing, provisioning or tool installation here.
    catalog = release_seed()  # Fail before native work if posts/dependencies/seed are not proven.
    require(text("xcodegen", "--version") == "Version: 2.46.0", "XcodeGen 2.46.0 required")
    require(text("xcodebuild", "-version") == "Xcode 27.2\nBuild version 27B52", "Xcode 27.2 required")
    bundle_id = args.bundle_id or os.environ.get("IOS_BUNDLE_ID", "local.recipeworkshop.prototype")
    require(re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", bundle_id), "Invalid bundle ID")
    build = args.build_number or (
        build_number(os.environ) if os.environ.get("GITHUB_ACTIONS") == "true" else "1.0.1"
    )
    require(re.fullmatch(r"[1-9][0-9]{0,3}\.[0-9]{1,2}\.[0-9]{1,2}", build), "Invalid build number")
    require(args.work.is_absolute(), "Use an absolute work directory outside the checkout")
    work = args.work.resolve()
    require(not work.is_relative_to(ROOT), "Keep release output outside the checkout")
    work.mkdir(mode=0o700, parents=True, exist_ok=False)
    expected = dict(
        sha=None if args.unsigned_snapshot else text("git", "-C", ROOT, "rev-parse", "HEAD"),
        source_kind="unsigned-snapshot" if args.unsigned_snapshot else "git",
        build=build, version=version(), bundle_id=bundle_id,
        catalog_sha256=hashlib.sha256(catalog).hexdigest(),
        run_id=os.environ.get("GITHUB_RUN_ID", ""),
        run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT", ""),
    )
    (work / "candidate.json").write_text(json.dumps(expected, indent=2) + "\n")
    run("xcodegen", "generate", cwd=IOS)
    run(
        "xcodebuild", "archive", "-project", IOS / "RecipeWorkshop.xcodeproj",
        "-scheme", "RecipeWorkshop", "-configuration", "Release",
        "-destination", "generic/platform=iOS", "-archivePath", work / "RecipeWorkshop.xcarchive",
        "-derivedDataPath", work / "DerivedData", "-disableAutomaticPackageResolution",
        "CODE_SIGNING_ALLOWED=NO", "CODE_SIGNING_REQUIRED=NO",
        "SWIFT_ACTIVE_COMPILATION_CONDITIONS=", "DEBUG_INFORMATION_FORMAT=dwarf-with-dsym",
        f"PRODUCT_BUNDLE_IDENTIFIER={bundle_id}", f"CURRENT_PROJECT_VERSION={build}", "-quiet",
        cwd=IOS,
    )
    validate(work)


def validate(work):
    expected = metadata(work)
    archive_path = work / "RecipeWorkshop.xcarchive"
    app = archive_path / "Products/Applications/RecipeWorkshop.app"
    check_app(app, expected)
    require(not (app / "_CodeSignature").exists(), "Preflight archive must be unsigned")
    require(not (app / "embedded.mobileprovision").exists(), "Unsigned preflight contains provisioning")
    require(any((archive_path / "dSYMs").glob("*.dSYM")), "Archive has no symbols")
    check_symbols(archive_path, app)
    print(f"Unsigned archive validated: {archive_path} ({expected['build']})")


def check_symbols(archive_path, app):
    executable = app / read_plist(app / "Info.plist")["CFBundleExecutable"]
    dwarf = archive_path / "dSYMs/RecipeWorkshop.app.dSYM/Contents/Resources/DWARF" / executable.name
    require(dwarf.is_file(), "Missing application DWARF symbols")
    def uuids(path):
        matches = re.findall(r"UUID: ([0-9A-Fa-f-]{36}) \(([^)]+)\)", text("xcrun", "dwarfdump", "--uuid", path))
        require(bool(matches), "No Mach-O UUIDs found")
        return {arch: uuid.upper() for uuid, arch in matches}
    binary_uuids = uuids(executable)
    require("arm64" in binary_uuids and binary_uuids == uuids(dwarf), "dSYM UUID/architecture mismatch")


def export_options(team):
    require(re.fullmatch(r"[A-Z0-9]{10}", team), "Invalid protected team ID")
    return dict(
        method="app-store-connect", destination="export", teamID=team,
        signingStyle="automatic", manageAppVersionAndBuildNumber=False,
        testFlightInternalTestingOnly=True, uploadSymbols=True,
    )


def unpack_ipa(ipa, destination):
    with zipfile.ZipFile(ipa) as source:
        total = 0
        for item in source.infolist():
            path = Path(item.filename)
            require(not path.is_absolute() and ".." not in path.parts, "Unsafe IPA member")
            require((item.external_attr >> 16) & 0o170000 != 0o120000, "Symlink in IPA")
            total += item.file_size
        require(total <= 1_000_000_000, "Unreasonably large IPA")
        source.extractall(destination)
        # zipfile intentionally ignores Unix modes; preserve only ordinary rwx bits
        # so the exported executable can be validated without accepting symlinks/setuid.
        for item in source.infolist():
            path = destination / item.filename
            mode = (item.external_attr >> 16) & 0o777
            if mode and path.is_file():
                path.chmod(mode)
    apps = list((destination / "Payload").glob("*.app"))
    require(len(apps) == 1, "Expected exactly one exported app")
    return apps[0]


def inspect_signed(app, expected, team):
    check_app(app, expected)
    run(
        "codesign", "--verify", "--deep", "--strict", "--test-requirement",
        # codesign treats a requirement without a leading '=' as a file path.
        f'=anchor apple generic and certificate leaf[subject.OU] = "{team}"', app,
    )
    entitlements = plistlib.loads(subprocess.check_output(
        ["codesign", "--display", "--entitlements", ":-", str(app)],
        stderr=subprocess.PIPE, env=validation_env(),
    ))
    require(entitlements.get("get-task-allow") is False, "Export is debuggable")
    require(entitlements.get("beta-reports-active") is True, "Not a TestFlight export")
    require(
        entitlements.get("application-identifier") == f"{team}.{expected['bundle_id']}"
        and entitlements.get("com.apple.developer.team-identifier") == team,
        "Wrong signed identity",
    )
    profile = plistlib.loads(subprocess.check_output(
        ["security", "cms", "-D", "-i", str(app / "embedded.mobileprovision")],
        stderr=subprocess.PIPE, env=validation_env(),
    ))
    require(profile.get("TeamIdentifier") == [team], "Wrong profile team")
    require(not profile.get("ProvisionedDevices") and not profile.get("ProvisionsAllDevices"),
            "Development, ad-hoc or enterprise profile is not allowed")
    require(profile.get("Entitlements", {}).get("get-task-allow") is False,
            "Debug provisioning is not allowed")
    require(profile.get("Entitlements", {}).get("application-identifier")
            == f"{team}.{expected['bundle_id']}", "Wrong profile app identity")
    require(profile.get("Entitlements", {}).get("beta-reports-active") is True,
            "Profile is not TestFlight capable")
    require(profile.get("ExpirationDate", datetime.datetime.min)
            > datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None),
            "Expired distribution profile")


def release_guard():
    import importlib.util
    spec = importlib.util.spec_from_file_location("release_guard", ROOT / "ci/release-guard.py")
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    return guard


def gated(expected):
    require(expected.get("source_kind") == "git", "Unsigned snapshots can never enter the signing lane")
    guard = release_guard()
    repo = guard.release_context(os.environ, expected["sha"])
    require(os.environ.get("GITHUB_ACTIONS") == "true", "Upload is hosted-workflow only")
    require(
        expected["run_id"] == os.environ.get("GITHUB_RUN_ID")
        and expected["run_attempt"] == os.environ.get("GITHUB_RUN_ATTEMPT"),
        "Archive must come from this workflow attempt",
    )
    require(expected["bundle_id"] == os.environ.get("IOS_BUNDLE_ID")
            and not expected["bundle_id"].startswith("local."), "Invalid distribution bundle ID")
    # Signing never consumes a developer's uncommitted inputs.
    changes = text("git", "-C", ROOT, "status", "--porcelain", "--untracked-files=normal",
                   "--", "app/ios", "app/ios-core", "app/shared", "_posts", "ci", ".github")
    require(not changes, "Release inputs differ from the immutable checkout")
    return guard.verify(repo, expected["sha"])


def owner_mac_gate(sha):
    # An operator-owned Mac is not a public-repository Actions runner.
    require(sys.platform == "darwin" and not os.environ.get("CI") and not os.environ.get("GITHUB_ACTIONS"),
            "Direct delivery requires a trusted Mac outside CI")
    require(re.fullmatch(r"[a-f0-9]{40}", sha or ""), "Supply the full owner-approved main SHA")
    require(text("git", "-C", ROOT, "rev-parse", "HEAD") == sha, "Checkout differs from approved SHA")
    require(not text("git", "-C", ROOT, "status", "--porcelain"), "Use a clean checkout")
    require(os.environ.get("IOS_BUNDLE_ID") == "in.recipeworkshop.app", "Unexpected app identity")
    guard = release_guard()
    repo = "akshob/recipeworkshop"
    require(guard.api("user").get("login") == repo.split("/")[0], "Only the repository owner may release")
    require(guard.api(f"repos/{repo}/commits/main").get("sha") == sha, "Not the current main commit")
    return guard.verify(repo, sha)


def mac_upload(args):
    require(not args.unsigned_snapshot and not args.bundle_id and args.build_number,
            "Direct delivery requires a new build number and no snapshot or bundle override")
    key_path = Path(os.environ.pop("ASC_KEY_PATH", ""))
    require(not os.environ.get("ASC_KEY_P8") and key_path.is_absolute() and key_path.is_file()
            and not key_path.is_symlink() and not key_path.resolve().is_relative_to(ROOT)
            and key_path.stat().st_uid == os.getuid() and key_path.stat().st_mode & 0o077 == 0,
            "Set ASC_KEY_PATH to an owner-only key outside the checkout, not ASC_KEY_P8")
    owner_mac_gate(args.approved_sha)
    archive(args)  # Always rebuild; never adopt an existing developer or CI archive.

    def check(expected):
        require(expected.get("source_kind") == "git" and expected.get("sha") == args.approved_sha
                and expected.get("bundle_id") == os.environ.get("IOS_BUNDLE_ID")
                and expected.get("build") == args.build_number, "Unexpected local release candidate")
        return owner_mac_gate(args.approved_sha)

    upload(args.work, gate=check, key_path=key_path)


def retain_symbols(work, expected):
    recipient = os.environ.get("SYMBOL_AGE_RECIPIENT", "")
    require(re.fullmatch(r"age1[0-9a-z]{58}", recipient), "Set an owner-controlled age recipient")
    run("age", "--version")
    # Encrypt before artifact upload: public-repository artifacts are not private storage.
    with tempfile.TemporaryDirectory(dir=work, prefix="symbols-") as temp:
        plain = Path(temp) / "symbols.tar.gz"
        with tarfile.open(plain, "w:gz") as archive_file:
            archive_file.add(work / "RecipeWorkshop.xcarchive/dSYMs", arcname="dSYMs")
            archive_file.add(work / "candidate.json", arcname="candidate.json")
        encrypted = work / "symbols.tar.gz.age"
        run("age", "-r", recipient, "-o", encrypted, plain)
    return encrypted


def upload(work, *, gate=None, key_path=None):
    # Remove private material before *any* validation or GitHub subprocess is started.
    key_material = os.environ.pop("ASC_KEY_P8", "")
    validate(work)
    expected = metadata(work)
    check = gate or gated
    ci_url = check(expected)
    team = os.environ.get("IOS_TEAM_ID", "")
    options = export_options(team)
    key_id = os.environ.get("ASC_KEY_ID", "")
    issuer = os.environ.get("ASC_ISSUER_ID", "")
    require(re.fullmatch(r"[A-Z0-9]{10}", key_id), "Invalid ASC key ID")
    require(re.fullmatch(
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        issuer,
    ), "Invalid ASC issuer")
    if key_path is not None:
        key_material = key_path.read_text()
    require(key_material.startswith("-----BEGIN PRIVATE KEY-----"), "Missing ASC key")
    require(re.fullmatch(r"[1-9][0-9]+", os.environ.get("IOS_ASC_APP_ID", "")), "Missing ASC app ID")
    retain_symbols(work, expected)  # Mandatory before any upload, not a best-effort public artifact.
    (work / "ExportOptions.plist").write_bytes(plistlib.dumps(options))
    with tempfile.TemporaryDirectory(dir=work, prefix="auth-") as auth:
        key = Path(auth) / f"AuthKey_{key_id}.p8"
        key.write_text(key_material)
        key.chmod(0o600)
        key_material = ""
        run(
            "xcodebuild", "-exportArchive", "-archivePath", work / "RecipeWorkshop.xcarchive",
            "-exportPath", work / "export", "-exportOptionsPlist", work / "ExportOptions.plist",
            "-allowProvisioningUpdates", "-authenticationKeyPath", key,
            "-authenticationKeyID", key_id, "-authenticationKeyIssuerID", issuer,
            env={k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")},
        )
        ipas = list((work / "export").glob("*.ipa"))
        require(len(ipas) == 1, "Expected exactly one cloud-signed IPA")
        with tempfile.TemporaryDirectory(dir=work, prefix="inspection-") as inspection:
            app = unpack_ipa(ipas[0], Path(inspection))
            inspect_signed(app, expected, team)  # Inspect the actual signed payload before upload.
            check_symbols(work / "RecipeWorkshop.xcarchive", app)
        check(expected)  # Recheck the same delivery policy immediately before upload.
        upload_env = os.environ.copy()
        upload_env.pop("GH_TOKEN", None)
        upload_env.pop("GITHUB_TOKEN", None)
        upload_env["API_PRIVATE_KEYS_DIR"] = auth
        # altool's documented key search path also uses ~/.appstoreconnect/private_keys.
        # A temporary HOME avoids reusing or overwriting any persistent key.
        home = Path(auth) / "home"
        keys = home / ".appstoreconnect/private_keys"
        keys.mkdir(parents=True, mode=0o700)
        shutil.copyfile(key, keys / key.name)
        (keys / key.name).chmod(0o600)
        upload_env["HOME"] = str(home)
        run(
            "xcrun", "altool", "--upload-app", "-f", ipas[0], "-t", "ios",
            "--apiKey", key_id, "--apiIssuer", issuer, env=upload_env,
        )
        receipt = expected | {"ci_url": ci_url, "upload": "accepted", "delivery": "mac" if key_path else "hosted"}
        (work / "upload-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print(f"Upload accepted: {expected['bundle_id']} {expected['version']} ({expected['build']})")
        # Read-only, bounded exact-build processing verification. No invitations/group mutation.
        import asc_processing
        asc_processing.monitor(
            app_id=os.environ["IOS_ASC_APP_ID"], bundle_id=expected["bundle_id"],
            version=expected["version"], build=expected["build"],
            key=key, key_id=key_id, issuer=issuer, report=work / "processing.json",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("archive", "validate", "upload", "mac-upload"))
    parser.add_argument("--approved-sha", help="Explicit owner authorization for this exact main commit on a trusted Mac")
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--bundle-id")
    parser.add_argument("--build-number")
    parser.add_argument("--unsigned-snapshot", action="store_true",
                        help="Offline, no Git required, records no SHA and is never signable")
    args = parser.parse_args()
    if args.command == "mac-upload":
        mac_upload(args)
        return
    if args.approved_sha:
        parser.error("--approved-sha only applies to mac-upload")
    if args.command != "archive" and (args.unsigned_snapshot or args.bundle_id or args.build_number):
        parser.error("Snapshot/identity/build options are archive-only; validate/upload use the recorded candidate")
    if args.command == "archive":
        archive(args)
    elif args.command == "validate":
        validate(args.work)
    else:
        upload(args.work)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        # Do not echo command output, ASC response bodies, tokens or credential material.
        raise SystemExit(f"TestFlight preflight/release stopped: {type(error).__name__}: {error}") from None
