# Hosted checks and internal beta

`CI` runs on PRs and every push to `main`. PR routing lives in `route.py`;
renames include deleted inputs. Unknown inputs and CI changes run all lanes.
Platform-only changes run that platform; shared inputs run both. Demo catalog
changes also run Worker tests. Posts run website/catalog, not native builds.
Every main push runs **Checks, iOS iPhone, iOS Duo, Android, Catalog, Website,
Worker**, then **Release checks**. Keep the matrix names synchronized with
`job_contract.py`, shared by the exact-SHA release guard and timing tool.
Obsolete CI is cancelled. iPhone and Duo run in separate hosted matrix jobs,
in parallel with Android, with no matrix fail-fast and at most two concurrent
iOS jobs. Each iOS destination is bounded to 50 minutes and has independent
cache/restore keys and destination/SHA/attempt-qualified test artifacts.
The `ios` aggregate dependency must succeed for **Release checks** to pass;
the release guard also requires both named destination jobs individually.

Actions are commit-pinned (annotated tags peeled to commits), checkouts do not
retain credentials, and tokens are read-only. PRs receive no service/signing
secrets. Main and PR checks use scoped tool/dependency caches; signing uses no
native cache or PR artifact. Nothing here publishes Pages, a feed, or a Worker.
The website build explicitly uses an empty base URL for the custom apex domain.

## Coverage and limits

- iOS: Swift core and policy packages, policy Release checks, Xcode unit/UI
  suite in full on **each** of iPhone 18 Pro and iPhone Duo, with a 240-second
  maximum per-test execution allowance. Each xcresult must contain exact passing
  `nodeIdentifierURL` cases for both empty-catalog and synthetic cooking/relaunch
  UI journeys and the state round-trip unit case. Missing/skipped cases fail.
  The demo JSON belongs only to the UI-test runner, never the shipped app.
- Android: unit, Debug/unsigned Release build, lint, smoke-driver host tests,
  then the owner's accessibility-driven smoke with a prebuilt Debug APK on the
  disposable hosted emulator at `emulator-5554`. It clears only that Debug
  application's state. No device discovery or instrumentation-task placeholder.
  Current device journey covers meal selection, recipe, save, process death,
  relaunch and Saved; it does not establish physical posture/accessibility fidelity.
- Catalog: configured tests, deterministic export, seed parity. This cannot
  establish editorial or redistribution approval.
- Worker: Node 22 package tests, no live service. Website: Pages build and
  offline recipe/index links and source-exclusion checks.

The documented hosted image label is `xcode-27`; **Xcode 27.2 (27B52)** and
**XcodeGen 2.46.0** are required, not silently substituted. Actionlint 1.7.12
predates that label, so only its exact unknown-label warning is ignored.
There is no self-hosted fallback. Record successful cold/warm run links and
timings independently for the parallel destinations before claiming timing
acceptance; the 50-minute job bounds are not performance evidence. Duo simulator
coverage is not evidence of physical fold/posture transitions.

The script now requires exactly one explicit destination per invocation.
For local reproduction, run one at a time (not in parallel on a shared Mac):

```sh
RUNNER_TEMP="$(mktemp -d)" bash ci/ios-checks.sh phone
RUNNER_TEMP="$(mktemp -d)" bash ci/ios-checks.sh duo
```

After owner publication, retain the first successful main-push attempt whose
cache logs confirm misses, then an owner-authorized rerun of the **same SHA**
after cache population with confirmed hits. Record both run IDs and attempt
numbers. Read their per-lane queue/duration, per-step duration, and parallel
native wall time across **iOS iPhone, iOS Duo and Android** without starting
another run:

```sh
python3 ci/timings.py --repo akshob/recipeworkshop \
  --cold RUN_ID:1 --warm RUN_ID:2 --output /tmp/recipeworkshop-ci-timings.json
```

Requires read-only `gh` access after publication. This helper neither runs jobs
nor changes caches. It rejects different SHAs, failed/non-push attempts and
missing/duplicate/skipped native destination jobs; a legacy single `iOS` job
cannot substitute for the two destinations. Cache classification must be
confirmed independently for each destination from its logs, not inferred from
speed. Grouped script phases are explicitly reported as grouped,
not fabricated simulator-boot/UI splits. No timing acceptance is claimed yet.

## Offline unsigned preflight on an Xcode 27.2 Mac

Requires installed XcodeGen 2.46.0; no installation, credentials, Git metadata,
signing, keychain mutation or provisioning is performed by these commands.
Use a **new absolute output directory outside the source snapshot**:

```sh
DEVELOPER_DIR=/Applications/Xcode_27.2.app/Contents/Developer \
  bash app/ios/tools/testflight.sh archive --unsigned-snapshot \
  --work /tmp/recipeworkshop-unsigned-preflight
bash app/ios/tools/testflight.sh validate \
  --work /tmp/recipeworkshop-unsigned-preflight
```

An unsigned snapshot records `source_kind: unsigned-snapshot` and `sha: null`;
it can **never** enter the hosted signing path. This mode works from an isolated
source tar snapshot without `.git`. Include the complete XcodeGen inputs,
including the UI-test-only JSON; the archive inspector rejects any demo fixture
or debug/test launch marker inside the shipped application. It verifies
identity/version/build, empty catalog byte parity, Mach-O executable, AppIcon,
unsigned status and matching arm64 dSYM UUIDs.

## Manual TestFlight (owner setup required; not run by local checks)

Workflow name: **iOS internal TestFlight**; environment: **testflight**.
The owner alone can dispatch on main or rerun it. Both original and triggering
actors are checked. Configure required environment reviewers, prevent
self-review, and restrict deployments explicitly to main before use. Those
repository settings cannot be created or guaranteed by workflow YAML.

Protected variables: `IOS_BUNDLE_ID`, `IOS_TEAM_ID`, `IOS_ASC_APP_ID` (numeric ASC
app record), `SYMBOL_AGE_RECIPIENT` (owner-controlled age public recipient).
Protected secrets: this app's `ASC_KEY_ID`, `ASC_ISSUER_ID`, `ASC_KEY_P8`.
No credentials from other apps. Store the age private identity outside GitHub;
test owner decryption before the first release.

The exact checked-out SHA must have a completed successful **push** CI on main,
in this repository and workflow, with every required job actually successful in
the current CI attempt, including **iOS iPhone**, **iOS Duo** and **Android**.
No ancestor, docs-only, manual-CI, fork, skipped-lane or
nonowner-rerun exceptions. Recheck after environment approval, before signing,
and immediately before upload. A signing archive must come from the same
workflow attempt, a clean Git checkout, and never an unsigned snapshot.

Export uses `destination=export` and `testFlightInternalTestingOnly=true`.
Inspect the cloud-signed IPA (resources, identity, Apple signing requirement,
nondebug entitlements and distribution profile) before the separate upload.
Private key material is removed from the subprocess environment before
validation; keys live only in temporary restricted directories and are cleaned.
No plaintext symbols, keys, IPA, archive, or raw upload logs become artifacts.

Only owner-encrypted `symbols.tar.gz.age` plus nonsensitive candidate/upload/
processing receipts are retained for 90 days. Decrypt with the owner's age
identity, then unpack the dSYMs and candidate manifest privately. A missing
recipient/encryption failure blocks upload. ASC processing polls only the exact
app, marketing version, platform and build, for at most 40 attempts / 20 minutes;
ambiguity, external audience, expiry, failure or unknown states fail closed.
JWTs use the established PyJWT/cryptography libraries, expire after five minutes,
and are never logged or forwarded across redirects.

No automatic tester/group mutations, bulk invitations, external testing, public
release or production endpoints. Processing `VALID` and `INTERNAL_ONLY` do not
verify physical tester installation; that still requires owner verification. App registration,
agreements, disclosures, signing authorization, protected environment setup,
internal tester assignment and actual hosted/store acceptance remain owner gates.

## Portable verification evidence

```sh
python3 -m pip install -r ci/requirements.txt -r app/shared/requirements.txt
python3 ci/verify.py --actionlint /absolute/path/to/actionlint \
  --evidence /tmp/recipeworkshop-ci-evidence --site /path/to/existing/site \
  --node-bin /path/to/node22/bin
```

This writes `report.json` and one log per check without native builds or service
access. It runs helper/guard/routing negative tests, catalog checks, Android
smoke-driver host tests, actionlint and Bash syntax. The optional `--node-bin`
also runs the configured Worker package checks using installed dependencies.
`workflow-lint.py --download`
explicitly fetches checksum-pinned actionlint 1.7.12 on hosted Linux; the default
uses an installed binary offline. ShellCheck is not bundled.
