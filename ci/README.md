# Hosted checks and internal beta

`CI` runs on PRs and every push to `main`. PR routing lives in `route.py`;
renames include deleted inputs. Unknown inputs and CI changes run all lanes.
Platform-only changes run that platform; shared inputs run both. Demo catalog
changes also run Worker tests. Posts run website/catalog, not native builds.
Every main push runs **Checks, iOS iPhone, iOS Duo, Android, Catalog, Website,
Worker**, then **Release checks**. Keep the matrix names synchronized with
`job_contract.py`, shared by the exact-SHA release guard and timing tool.
Obsolete CI is cancelled. iPhone and Duo have separate matrix jobs in parallel
with Android, without fail-fast. On main, GitHub runs portable Swift checks
and verifies native results; on PRs, simulator jobs use hosted Xcode only.
The `ios` aggregate dependency is checked against the individual matrix jobs,
not trusted by result string alone. **Release checks** and the release guard
accept actual passes or the narrowly proven hosted acquisition gaps described
below; each named destination is still required as a real job record.

Actions are commit-pinned (annotated tags peeled to commits), checkouts do not
retain credentials, and tokens are read-only. PRs receive no service/signing
secrets. Main and PR checks use scoped tool/dependency caches; signing uses no
native cache or PR artifact. Nothing here publishes Pages, a feed, or a Worker.
The website build explicitly uses an empty base URL for the custom apex domain.

## Main push: trusted native results

The hosted `xcode-27` pool can abandon queued jobs before any step starts.
Even a correct release summary cannot change GitHub's overall conclusion for
such a run. On `main`, Ubuntu runs Swift package checks and waits up to 30
minutes for the owner to report both native suites. The hosted job has no
connection to the Mac. It reads commit statuses for its exact SHA, destination,
workflow run ID and attempt. A stale, missing, failed, malformed or non-owner
result cannot satisfy the check. A rerun requires new simulator results.

The owner's private verifier handles trusted local pushes. It checks that
the run is an owner-triggered push of the locally pushed `main` commit and
tests the committed app inputs on isolated simulators, one at a time. Only
the status and test counts go back to GitHub, not screenshots or logs. Never
attach the Mac as a self-hosted runner or run code supplied by a public PR.

For a push from a different checkout, or if private automation is offline,
use a reviewed, clean checkout of the current `main` on a trusted Mac with
Xcode 27.2, XcodeGen 2.46.0, both runtimes and `gh` authenticated as the
repository owner with commit-status write access. Substitute the active run
ID and attempt. Run the two commands sequentially, outside GitHub Actions:

```sh
python3 ci/ios-status.py verify phone --run-id RUN_ID --attempt ATTEMPT
python3 ci/ios-status.py verify duo --run-id RUN_ID --attempt ATTEMPT
```

The commands verify the owner and SHA, run `ci/ios-checks.sh` and validate
the actual XCTest bundle before reporting. They cannot replace an existing
result. For a failed or interrupted attempt, fix the issue and rerun the full
workflow. The read-only `wait` mode used in Actions cannot publish statuses.

## Positively verified hosted runner acquisition gaps

Only a completed/cancelled test lane is nonblocking when **all** of the
following evidence is fetched read-only from GitHub and verified:

- The job belongs to the exact run, attempt and SHA and has the expected name
  and hosted runner label. It has `runner_id=0`, empty runner/group names,
  group ID zero and an explicitly empty step list: no runner ever picked it up.
- Its Check Run is bound to the same job URL, name, SHA and check suite, and was
  issued by GitHub Actions (`github-actions`, app ID 15368, owner `github`).
- The full annotation list contains exactly one failure annotation at `.github`,
  bound to that SHA, with this **exact** message:
  `The job was not acquired by Runner of type hosted even after multiple attempts`.

No heuristic based on `needs.ios.result=abandoned`, a cancelled conclusion,
elapsed time or empty runner fields is sufficient. `ci_evidence.py` fetches
attempt-specific jobs and Check Runs/annotations; mismatched identities,
missing/duplicate/skipped required jobs, unknown annotations, partial lists,
unverified API responses and read failures block. Actual failures, timeouts
after pickup and manual cancellations remain blocking. A matrix result may be
non-success only if every nonpassing child has this proof; an actual failed
child cannot hide behind an unavailable sibling. PR-routed-out lanes may still
be skipped normally, but required lanes may not.

The routing **Checks** job and **Release checks** policy job must actually pass;
they never receive acquisition-gap exceptions. Required coverage gaps emit
warnings and a step summary and remain `missing_coverage`, not test passes.
The workflow's overall conclusion may remain non-success when jobs were not
acquired: no conclusions are rewritten and no `continue-on-error` is added.
CI tokens stay read-only: iOS reads statuses, and the aggregator adds
`actions: read` and `checks: read` to `contents: read`. TestFlight also
needs `checks: read`.

`Release checks` runs `ci/ci_evidence.py aggregate` and writes
`$RUNNER_TEMP/ci-coverage.json`. A read-only audit of a specific completed
attempt can be reproduced locally (it reports blockers and exits nonzero
when any remain; this is not a delivery approval):

```sh
python3 ci/ci_evidence.py audit --repo OWNER/REPO --run RUN_ID --attempt ATTEMPT \
  --report /tmp/ci-coverage.json
```

## Coverage and limits

- iOS: Swift core and policy packages, policy Release checks, Xcode unit/UI
  suite in full on **each** of iPhone 18 Pro and iPhone Duo, with a 240-second
  maximum per-test execution allowance. Each xcresult must contain exact passing
  `nodeIdentifierURL` cases for both bundled-catalog and synthetic cooking/relaunch
  UI journeys and the state round-trip unit case. Missing/skipped cases fail.
  The demo JSON belongs only to the UI-test runner, never the shipped app.
- Android: unit, Debug/unsigned Release build, lint, smoke-driver host tests,
  then the owner's accessibility-driven smoke with a prebuilt Debug APK on the
  disposable API 35 AOSP automated test device at `emulator-5554`. It clears only that Debug
  application's state. No device discovery or instrumentation-task placeholder.
  Current device journey covers meal selection, recipe, save, process death,
  relaunch and Saved; it does not establish physical posture/accessibility fidelity.
- Catalog: deterministic, nonempty export of published posts. Website CI checks
  rendered feed parity. A post-only update does not change the last bundled seed;
  refresh that seed and check parity before signing the next native release.
- Worker: Node 22 package tests, no live service. Website: Pages build and
  offline recipe/index links and source-exclusion checks.

The documented hosted image label is `xcode-27`; **Xcode 27.2 (27B52)** and
**XcodeGen 2.46.0** are required, not silently substituted. Actionlint 1.7.12
predates that label, so only its exact unknown-label warning is ignored.
Record actual cache hits, misses and run timings separately. On `main`, iOS
job durations include the wait for private results; they are not simulator
execution durations. Do not infer simulator speed from these times. Duo simulator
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
Verified acquisition gaps never qualify as successful timing samples;
`timings.py` and the strict `jobs_pass` predicate still require actual passes.

## Offline unsigned preflight on an Xcode 27.2 Mac

Requires installed XcodeGen 2.46.0 and `app/shared/requirements.txt` in the active
Python environment; no installation, credentials, Git metadata,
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
including the UI-test-only JSON, `_posts` and `app/shared`; the inspector rejects any demo fixture
or debug/test launch marker inside the shipped application. It verifies
identity/version/build, published catalog byte parity, Mach-O executable, AppIcon,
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

The exact checked-out SHA must have completed **push** CI on main in this
repository and workflow, with each required job actually successful or having
the positive hosted-acquisition proof above in the current attempt, including
**iOS iPhone**, **iOS Duo** and **Android**. **Checks** and **Release checks**
must actually pass. The guard queries completed runs, not only overall-success
runs, and rechecks the current attempt before returning eligibility.
No ancestor, docs-only, manual-CI, fork, skipped-lane or
nonowner-rerun exceptions. Recheck after environment approval, before signing,
and immediately before upload. A signing archive must come from the same
workflow attempt, a clean Git checkout, and never an unsigned snapshot.

### Shared guard interfaces

The owner/SHA checks and administrator approval are independent of CI
eligibility. A CI report is **not** permission to sign, provision or upload.
Workflow entry points still enforce `release_context`; a separately maintained
local delivery path must enforce its own owner, exact-main, clean-checkout and
explicit approval controls before using CI evidence.

- `release_context(env, sha) -> repo`: unchanged owner dispatch/rerun,
  `refs/heads/main`, repository and immutable-SHA checks.
- `verify(repo, sha, get=api) -> str`: backward-compatible CI URL return type.
  Emits warnings/summary if there are verified missing-coverage gaps. Raises
  on blocking or unverified evidence. This function alone is CI policy, not an
  owner/admin approval check.
- `verify_report(repo, sha, get=api) -> dict`: structured CI evidence with
  `ci_eligibility` (`eligible_all_passed` or `eligible_with_runner_gaps`),
  `ci_url`, `sha`, `run_id`, `run_attempt`, `workflow_conclusion`, `coverage`,
  `passed`, `missing_coverage`, `runner_unavailable` proof records, empty
  `blocked`, and `release_approval: "not_assessed"`.
- `jobs_pass(jobs) -> bool`: unchanged strict all-pass coverage predicate.
  `eligible(run, repo, sha, workflow_id)` remains the strict successful-run
  identity predicate, not a substitute for the full gate.

CLI: `python3 ci/release-guard.py FULL_SHA --report /tmp/ci-eligibility.json`.
Its existing workflow owner/SHA/checkout checks are retained. The protected
`testflight` environment and its administrator/reviewer approval requirements
remain separate and unchanged. API access is GET-only; credentials and
annotation response bodies are not printed.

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
