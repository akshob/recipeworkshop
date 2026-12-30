import argparse
import datetime
import json
from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from test_ci import load

tf = load("testflight", "app/ios/tools/testflight.py")
asc = load("asc_processing", "app/ios/tools/asc_processing.py")


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.app = self.root / "RecipeWorkshop.app"
        self.app.mkdir()
        self.expected = dict(bundle_id="org.example.recipeworkshop", version="0.1.0", build="1.0.1")
        self.info = dict(
            CFBundleIdentifier=self.expected["bundle_id"], CFBundleVersion="1.0.1",
            CFBundleShortVersionString="0.1.0", CFBundlePackageType="APPL",
            CFBundleExecutable="RecipeWorkshop", ITSAppUsesNonExemptEncryption=False,
            CFBundleIcons={"CFBundlePrimaryIcon": {
                "CFBundleIconName": "AppIcon", "CFBundleIconFiles": ["AppIcon60x60"]
            }},
        )
        self.catalog = self.root / "catalog.json"
        self.catalog.write_text('{"version":1,"revision":1,"recipes":[]}')
        self.write_app()

    def write_app(self):
        (self.app / "Info.plist").write_bytes(plistlib.dumps(self.info))
        (self.app / "catalog.json").write_bytes(self.catalog.read_bytes())
        (self.app / "RecipeWorkshop").write_bytes(b"\xcf\xfa\xed\xferelease-executable")
        (self.app / "RecipeWorkshop").chmod(0o755)
        (self.app / "Assets.car").write_bytes(b"compiled-test-assets")
        (self.app / "AppIcon60x60@2x.png").write_bytes(b"test-icon")

    def test_empty_app_and_identity_checks(self):
        tf.check_app(self.app, self.expected, self.catalog)
        for field in ("CFBundleIdentifier", "CFBundleVersion", "CFBundleShortVersionString"):
            altered = self.info | {field: "wrong"}
            (self.app / "Info.plist").write_bytes(plistlib.dumps(altered))
            with self.assertRaises(ValueError):
                tf.check_app(self.app, self.expected, self.catalog)

    def test_demo_nested_fixture_and_debug_hooks_rejected(self):
        for name in ("catalog.demo.json", "Nested/Test.xctest", "Nested/key.p8"):
            path = self.app / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"test")
            with self.assertRaises(ValueError):
                tf.check_app(self.app, self.expected, self.catalog)
            path.unlink()
        for marker in (b"--demo-catalog", b"catalog.demo.json", b"--ui-testing",
                       b"RECIPEWORKSHOP_UI_TEST_CATALOG", b"RECIPEWORKSHOP_UI_TEST_SESSION"):
            (self.app / "RecipeWorkshop").write_bytes(b"\xcf\xfa\xed\xfe" + marker)
            with self.assertRaises(ValueError):
                tf.check_app(self.app, self.expected, self.catalog)

    def test_catalog_parity_nonempty_and_version(self):
        for value in (
            {"version": 1, "revision": 1, "recipes": [{"id": "not-approved"}]},
            {"version": 2, "revision": 1, "recipes": []},
            {"version": 1, "revision": True, "recipes": []},
        ):
            self.catalog.write_text(json.dumps(value))
            self.write_app()
            with self.assertRaises(ValueError):
                tf.check_app(self.app, self.expected, self.catalog)
        self.catalog.write_text('{"version":1,"revision":1,"recipes":[]}')
        self.write_app()
        (self.app / "catalog.json").write_text("{}")
        with self.assertRaises(ValueError):
            tf.check_app(self.app, self.expected, self.catalog)

    def test_unsigned_archive_does_not_read_credentials_or_sign(self):
        work = self.root / "work"
        def fake_text(*args):
            if args[0] == "xcodegen":
                return "Version: 2.46.0"
            if args[0] == "xcodebuild":
                return "Xcode 27.2\nBuild version 27B52"
            return "a" * 40
        args = argparse.Namespace(work=work, bundle_id=None, build_number="1.0.1",
                                  unsigned_snapshot=False)
        with patch.object(tf, "text", side_effect=fake_text), patch.object(tf, "run") as run:
            with patch.object(tf, "validate") as validate:
                # Deliberately no GITHUB_* or ASC_* inputs.
                with patch.dict(tf.os.environ, {}, clear=True):
                    tf.archive(args)
                validate.assert_called_once_with(work)
        commands = [call.args for call in run.call_args_list]
        self.assertEqual(len(commands), 2)
        command = commands[-1]
        self.assertIn("CODE_SIGNING_ALLOWED=NO", command)
        self.assertIn("Release", command)
        self.assertNotIn("-allowProvisioningUpdates", command)
        self.assertFalse(any("authentication" in str(arg) for arg in command))
        self.assertEqual(json.loads((work / "candidate.json").read_text())["bundle_id"],
                         "local.recipeworkshop.prototype")

    def test_explicit_unsigned_snapshot_never_needs_git_or_claims_sha(self):
        work = self.root / "snapshot"
        def fake_text(*args):
            self.assertNotEqual(args[0], "git")
            return "Version: 2.46.0" if args[0] == "xcodegen" else "Xcode 27.2\nBuild version 27B52"
        args = argparse.Namespace(work=work, bundle_id=None, build_number="1.0.1",
                                  unsigned_snapshot=True)
        with patch.object(tf, "text", side_effect=fake_text), patch.object(tf, "run"):
            with patch.object(tf, "validate"), patch.dict(tf.os.environ, {}, clear=True):
                tf.archive(args)
        data = json.loads((work / "candidate.json").read_text())
        self.assertIsNone(data["sha"])
        self.assertEqual(data["source_kind"], "unsigned-snapshot")
        with patch.object(tf, "text", side_effect=AssertionError("Git must not be used")):
            tf.metadata(work)
        with self.assertRaisesRegex(ValueError, "never"):
            tf.gated(data)

    def test_icon_executable_and_assets_required(self):
        for name in ("AppIcon60x60@2x.png", "Assets.car", "RecipeWorkshop"):
            self.write_app()
            (self.app / name).unlink()
            with self.assertRaises(ValueError):
                tf.check_app(self.app, self.expected, self.catalog)

    def test_symbols_require_matching_arm64_uuids(self):
        archive = self.root / "RecipeWorkshop.xcarchive"
        dwarf = archive / "dSYMs/RecipeWorkshop.app.dSYM/Contents/Resources/DWARF/RecipeWorkshop"
        dwarf.parent.mkdir(parents=True)
        dwarf.write_bytes(b"test-symbols")
        uuid = "00000000-0000-0000-0000-000000000001"
        with patch.object(tf, "text", return_value=f"UUID: {uuid} (arm64) /path"):
            tf.check_symbols(archive, self.app)
        with patch.object(tf, "text", side_effect=[
            f"UUID: {uuid} (arm64) /path", f"UUID: {uuid} (x86_64) /path"
        ]):
            with self.assertRaises(ValueError):
                tf.check_symbols(archive, self.app)

    def test_validation_subprocesses_do_not_inherit_credentials(self):
        with patch.dict(tf.os.environ, {"ASC_KEY_P8": "untrusted-key", "GH_TOKEN": "token"}):
            with patch.object(tf.subprocess, "check_output", return_value="ok") as output:
                tf.text("xcodegen", "--version")
                self.assertNotIn("ASC_KEY_P8", output.call_args.kwargs["env"])
                self.assertNotIn("GH_TOKEN", output.call_args.kwargs["env"])
            with patch.object(tf, "validate", side_effect=ValueError("validation")):
                with self.assertRaises(ValueError):
                    tf.upload(self.root)
                self.assertNotIn("ASC_KEY_P8", tf.os.environ)

    def test_export_is_internal_only_and_never_uploads_during_export(self):
        options = tf.export_options("ABCDEFGHIJ")
        self.assertEqual(options["destination"], "export")
        self.assertIs(options["testFlightInternalTestingOnly"], True)
        self.assertIs(options["manageAppVersionAndBuildNumber"], False)
        with self.assertRaises(ValueError):
            tf.export_options("")

    def test_build_numbers_bounded_and_rerun_distinct(self):
        env = dict(GITHUB_RUN_NUMBER="123", GITHUB_RUN_ATTEMPT="1")
        self.assertEqual(tf.build_number(env), "2.23.1")
        self.assertNotEqual(tf.build_number(env), tf.build_number(env | {"GITHUB_RUN_ATTEMPT": "2"}))
        for key, value in (("GITHUB_RUN_NUMBER", "999900"), ("GITHUB_RUN_ATTEMPT", "100")):
            with self.assertRaises(ValueError):
                tf.build_number(env | {key: value})

    def test_ipa_traversal_and_multiple_apps_rejected(self):
        ipa = self.root / "test.ipa"
        for members in (
            {"../outside": b"bad"},
            {"Payload/A.app/Info.plist": b"", "Payload/B.app/Info.plist": b""},
        ):
            with zipfile.ZipFile(ipa, "w") as archive:
                for name, value in members.items():
                    archive.writestr(name, value)
            with tempfile.TemporaryDirectory() as output:
                with self.assertRaises(ValueError):
                    tf.unpack_ipa(ipa, Path(output))

    def test_upload_rejected_before_credentials_when_not_gated(self):
        with patch.object(tf, "validate"), patch.object(tf, "metadata", return_value=self.expected):
            with patch.object(tf, "gated", side_effect=ValueError("not owner")):
                with patch.object(tf, "run") as run:
                    with self.assertRaises(ValueError):
                        tf.upload(self.root)
                    run.assert_not_called()

    def test_mac_gate_requires_owner_clean_current_main_and_real_ci_evidence(self):
        sha = 'a' * 40
        env = {'IOS_BUNDLE_ID': 'in.recipeworkshop.app'}
        with patch.dict(tf.os.environ, env, clear=True), patch.object(tf.sys, 'platform', 'darwin'), \
                patch.object(tf, 'text') as git, patch.object(tf, 'release_guard') as load_guard:
            guard = load_guard.return_value
            guard.verify.return_value = 'ci-url'
            git.side_effect = [sha, '']
            guard.api.side_effect = [{'login': 'akshob'}, {'sha': sha}]
            self.assertEqual(tf.owner_mac_gate(sha), 'ci-url')
            guard.verify.assert_called_once_with('akshob/recipeworkshop', sha)
            for host, local, status, owner, main in (
                ('true', sha, '', 'akshob', sha), ('', 'b' * 40, '', 'akshob', sha),
                ('', sha, ' M app/ios/project.yml', 'akshob', sha), ('', sha, '', 'other', sha),
                ('', sha, '', 'akshob', 'b' * 40),
            ):
                with self.subTest(host=host, local=local, owner=owner, main=main):
                    git.side_effect = [local, status]
                    guard.api.side_effect = [{'login': owner}, {'sha': main}]
                    with patch.dict(tf.os.environ, {'GITHUB_ACTIONS': host}), self.assertRaises(ValueError):
                        tf.owner_mac_gate(sha)

    def test_mac_delivery_rebuilds_and_rechecks_the_approved_candidate(self):
        sha = 'a' * 40
        args = argparse.Namespace(approved_sha=sha, work=self.root / 'candidate',
                                  unsigned_snapshot=False, build_number='1.0.2', bundle_id=None)
        key = self.root / 'key.p8'
        key.touch(mode=0o600)
        env = {'IOS_BUNDLE_ID': 'in.recipeworkshop.app', 'ASC_KEY_PATH': str(key)}
        expected = dict(sha=sha, source_kind='git', bundle_id=env['IOS_BUNDLE_ID'], build=args.build_number)
        with patch.dict(tf.os.environ, env, clear=True), patch.object(tf, 'owner_mac_gate') as gate, \
                patch.object(tf, 'archive') as archive, patch.object(tf, 'upload') as upload:
            tf.mac_upload(args)
            archive.assert_called_once_with(args)
            self.assertNotIn('ASC_KEY_PATH', tf.os.environ)
            recheck = upload.call_args.kwargs['gate']
            recheck(expected)
            self.assertEqual(gate.call_count, 2)
            for mismatch in ({'sha': 'c' * 40}, {'source_kind': 'unsigned-snapshot'}, {'build': '1.0.3'}):
                with self.assertRaises(ValueError):
                    recheck(expected | mismatch)
            args.unsigned_snapshot = True
            with self.assertRaises(ValueError):
                tf.mac_upload(args)

    def test_export_inspect_then_upload_order_and_private_environment(self):
        expected = self.expected | {"sha": "a" * 40, "source_kind": "git"}
        events = []
        def fake_run(*args, **kwargs):
            events.append(str(args[0]))
            self.assertNotIn("ASC_KEY_P8", kwargs.get("env", tf.validation_env()))
            self.assertNotIn("GH_TOKEN", kwargs.get("env", tf.validation_env()))
            if args[0] == "xcodebuild":
                export = self.root / "export"
                export.mkdir()
                (export / "RecipeWorkshop.ipa").write_bytes(b"synthetic-ipa")
        def fake_gate(_):
            self.assertNotIn("ASC_KEY_P8", tf.os.environ)
            return "https://github.com/example/repo/actions/runs/1"
        def fake_inspect(*_):
            events.append("inspect")
        asc_module = unittest.mock.Mock()
        env = dict(
            ASC_KEY_P8="-----BEGIN PRIVATE KEY-----\nsynthetic-not-a-real-key",
            ASC_KEY_ID="ABCDEFGHIJ", ASC_ISSUER_ID="00000000-0000-0000-0000-000000000001",
            IOS_ASC_APP_ID="123", IOS_TEAM_ID="ABCDEFGHIJ", GH_TOKEN="synthetic-github-token",
        )
        with patch.dict(tf.os.environ, env):
            with patch.object(tf, "validate"), patch.object(tf, "metadata", return_value=expected):
                with patch.object(tf, "gated", side_effect=fake_gate), patch.object(tf, "retain_symbols"):
                    with patch.object(tf, "run", side_effect=fake_run):
                        with patch.object(tf, "unpack_ipa", return_value=self.app):
                            with patch.object(tf, "inspect_signed", side_effect=fake_inspect), \
                                    patch.object(tf, "check_symbols") as symbols:
                                with patch.dict(sys.modules, {"asc_processing": asc_module}):
                                    with patch("builtins.print"):
                                        tf.upload(self.root)
                                symbols.assert_called_once()
        self.assertEqual(events, ["xcodebuild", "inspect", "xcrun"])
        self.assertEqual(list(self.root.glob("auth-*")), [])
        self.assertNotIn("synthetic-not-a-real-key", (self.root / "upload-receipt.json").read_text())
        asc_module.monitor.assert_called_once()

    def test_signed_ipa_identity_and_debug_entitlements(self):
        team = "ABCDEFGHIJ"
        entitlements = {
            "get-task-allow": False, "beta-reports-active": True,
            "application-identifier": f"{team}.{self.expected['bundle_id']}",
            "com.apple.developer.team-identifier": team,
        }
        profile = dict(
            TeamIdentifier=[team], Entitlements=entitlements,
            ExpirationDate=datetime.datetime.now() + datetime.timedelta(days=1),
        )
        for alteration in (None, {"get-task-allow": True}, {"beta-reports-active": False},
                           {"application-identifier": "wrong"}):
            entries = entitlements if alteration is None else entitlements | alteration
            with patch.object(tf, "check_app"), patch.object(tf, "run") as verify:
                with patch.object(tf.subprocess, "check_output",
                                  side_effect=[plistlib.dumps(entries), plistlib.dumps(profile)]):
                    if alteration is None:
                        tf.inspect_signed(self.app, self.expected, team)
                        args = verify.call_args.args
                        requirement = args[args.index("--test-requirement") + 1]
                        self.assertEqual(requirement, f'=anchor apple generic and certificate leaf[subject.OU] = "{team}"')
                    else:
                        with self.assertRaises(ValueError):
                            tf.inspect_signed(self.app, self.expected, team)


class ProcessingTests(unittest.TestCase):
    def payload(self, state="VALID"):
        return {
            "data": [{
                "id": "exact-build", "type": "builds",
                "attributes": dict(version="1.0.1", processingState=state,
                                   expired=False, buildAudienceType="INTERNAL_ONLY"),
                "relationships": {"preReleaseVersion": {"data": {"id": "release"}}},
            }],
            "included": [{
                "type": "preReleaseVersions", "id": "release",
                "attributes": {"version": "0.1.0", "platform": "IOS"},
            }],
        }

    def monitor(self, responses, **kwargs):
        calls = []
        iterator = iter(responses)
        def get(path):
            calls.append(path)
            if path.startswith("/v1/apps/"):
                return {"data": {"id": "123", "attributes": {"bundleId": "org.example.app"}}}
            result = next(iterator)
            if isinstance(result, Exception):
                raise result
            return result
        with patch("builtins.print"):
            result = asc.monitor(
                app_id="123", bundle_id="org.example.app", version="0.1.0", build="1.0.1",
                get=get, sleep=lambda _: None, clock=lambda: 0, interval=0,
                **kwargs,
            )
        return result, calls

    def test_exact_internal_build_processing_and_transient_wait(self):
        result, calls = self.monitor(
            [{"data": []}, ConnectionError(), self.payload("PROCESSING"), self.payload()],
            attempts=4,
        )
        self.assertEqual(result["asc_build_id"], "exact-build")
        query = asc.urllib.parse.parse_qs(asc.urllib.parse.urlsplit(calls[-1]).query)
        self.assertEqual(query["filter[app]"], ["123"])
        self.assertEqual(query["filter[version]"], ["1.0.1"])
        self.assertEqual(query["filter[preReleaseVersion.version]"], ["0.1.0"])
        self.assertTrue(all(path.startswith("/v1/") for path in calls))

    def test_timeout_and_bounds(self):
        with self.assertRaisesRegex(ValueError, "Timed out"):
            self.monitor([{"data": []}] * 2, attempts=2)
        with self.assertRaisesRegex(ValueError, "bound"):
            self.monitor([], attempts=41)

    def test_wrong_version_platform_external_unknown_and_processing_failures(self):
        changes = [
            ("version", "9.0.1"), ("expired", True), ("buildAudienceType", "APP_STORE_ELIGIBLE"),
            ("buildAudienceType", None), ("processingState", "INVALID"),
            ("processingState", "FAILED"), ("processingState", "UNKNOWN"),
        ]
        for key, value in changes:
            payload = self.payload()
            payload["data"][0]["attributes"][key] = value
            with self.subTest(key=key, value=value):
                with self.assertRaises(ValueError):
                    asc.exact_build(payload, "0.1.0", "1.0.1")
        for key, value in (("platform", "MAC_OS"), ("version", "9.0")):
            payload = self.payload()
            payload["included"][0]["attributes"][key] = value
            with self.assertRaises(ValueError):
                asc.exact_build(payload, "0.1.0", "1.0.1")

    def test_duplicate_truncated_and_missing_relationship_rejected(self):
        payload = self.payload()
        payload["data"].append(payload["data"][0])
        for altered in (payload, self.payload() | {"links": {"next": "more"}}):
            with self.assertRaises(ValueError):
                asc.exact_build(altered, "0.1.0", "1.0.1")
        payload = self.payload()
        payload["included"] = []
        with self.assertRaises(ValueError):
            asc.exact_build(payload, "0.1.0", "1.0.1")

    def test_redirect_never_forwards_auth(self):
        with self.assertRaises(ValueError):
            asc.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.invalid")

    def test_jwt_not_logged_and_get_only(self):
        with tempfile.TemporaryDirectory() as work:
            key = Path(work) / "key.p8"
            key.write_text("synthetic-not-an-apple-key")
            jwt = unittest.mock.Mock()
            jwt.encode.return_value = "synthetic-token"
            response = unittest.mock.MagicMock()
            response.__enter__.return_value.read.return_value = b'{"data":[]}'
            opener = unittest.mock.Mock()
            opener.open.return_value = response
            with patch.dict(sys.modules, {"jwt": jwt}):
                with patch.object(asc.urllib.request, "build_opener", return_value=opener):
                    get = asc.api_reader(key, "KEY", "issuer")
                    self.assertEqual(get("/v1/builds?limit=2"), {"data": []})
                    with self.assertRaises(ValueError):
                        get("https://example.invalid")
            request = opener.open.call_args.args[0]
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.headers["Authorization"], "Bearer synthetic-token")
            self.assertEqual(jwt.encode.call_args.kwargs["algorithm"], "ES256")


if __name__ == "__main__":
    unittest.main()
