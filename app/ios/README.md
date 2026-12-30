# Recipe Workshop for iOS

Native SwiftUI v1, deployment minimum **iOS 17**. The project is described by
`project.yml` (XcodeGen); the only package dependency is the local
`../ios-core` library, `RecipeCore`. No account or analytics SDK is required.
The only live service is the website's read-only recipe feed. The internal
TestFlight workflow requires owner setup before upload.

## Internal TestFlight

Use the manual **iOS internal TestFlight** workflow only for a reviewed
`main` commit with completed push CI on that exact SHA. A job that GitHub
confirms never acquired a runner is reported as unavailable. That does not
count as a test pass or prevent internal delivery. A real test failure,
timeout after runner pickup, manual cancellation, skipped job, missing
evidence, ancestor, PR-only run or developer archive does not qualify. The owner
must start the workflow and any reruns. The release snapshot must match the
published recipe export. Apple's `testFlightInternalTestingOnly` option remains set.

### Unsigned preflight on a Mac

With Xcode 27.2, XcodeGen 2.46.0 and the Python dependencies from
`app/shared/requirements.txt`, from the repository root:

```sh
work=$(mktemp -d)/candidate
bash app/ios/tools/testflight.sh archive --unsigned-snapshot --work "$work"
bash app/ios/tools/testflight.sh validate --work "$work"
```

This does not sign, provision, upload, or claim a passing Git SHA. The output
includes the archive and candidate metadata. Do not attach these developer
artifacts to a public issue or use them in the distribution workflow.

### One-time owner setup

1. Register the app's permanent bundle ID, create its App Store Connect
   record and internal group, and review any agreements and compliance
   requirements. Verify the GitHub-hosted Xcode 27 image is available.
2. Configure the GitHub `testflight` environment **before dispatch**. Restrict
   deployments to the branch `main`, require a reviewer, prevent self-review
   and arrange for a second eligible reviewer. Do not permit administrator bypass.
3. Set environment variables `IOS_BUNDLE_ID`, `IOS_TEAM_ID`, `IOS_ASC_APP_ID`
   (the numeric Apple ID of this app), and `SYMBOL_AGE_RECIPIENT` (the public
   `age1...` recipient for the owner who will decrypt symbols). Keep the age
   private key outside GitHub. Set environment secrets `ASC_KEY_ID`,
   `ASC_ISSUER_ID`, and `ASC_KEY_P8` for authorized cloud signing and App Store
   Connect access. Do not put private data in the source or share another app's key.

### Trusted Mac fallback

If the upload job itself cannot obtain an Xcode runner, do not wait on that
pool. Confirm no upload is running or already present in App Store Connect.
Cancel any still-queued upload before switching paths. Run this manually on
a trusted Mac, **never** on PR input or as a public self-hosted runner.

Use a fresh checkout of `akshob/recipeworkshop` at the approved `main` SHA,
Xcode 27.2, XcodeGen 2.46.0, `age`, `gh` authenticated as the repository owner
and Python dependencies in `app/ios/tools/requirements-testflight.txt` and `app/shared/requirements.txt`.
Supply the four release variables above, `ASC_KEY_ID`, `ASC_ISSUER_ID` and
`ASC_KEY_PATH` (absolute path to an owner-only `.p8` file outside the repo).
Do not export `ASC_KEY_P8` on this path. Set `APPROVED_SHA` to the full
reviewed commit and `NEW_BUILD` to an unused increasing three-part build number.

```sh
work=$(mktemp -d)/candidate
bash app/ios/tools/testflight.sh mac-upload --approved-sha "$APPROVED_SHA" \
  --build-number "$NEW_BUILD" --work "$work"
```

This separate owner action checks GitHub identity, exact `main` and CI evidence,
builds a fresh archive, and repeats the checks before signing and upload. It
does not dispatch GitHub Actions. Keep the encrypted symbols and receipts in
private storage; remove the temporary archive and IPA when finished.

### After approval

Inspect the candidate SHA before approving the protected job. The workflow
rechecks CI, archives, encrypts the matching dSYMs, exports the signed IPA,
checks its identity and contents, then uploads and checks the exact build's
processing state. Keep the encrypted symbols for crash diagnosis. An upload
receipt alone does not prove availability. If monitoring times out, check
App Store Connect for that build before retrying. Once processed as internal,
assign the build to the intended tester group and confirm an actual install.
There is no automatic tester enrollment, external or public distribution.

## Generate and open on a Mac

With Xcode and XcodeGen installed:

```sh
cd app/ios
xcodegen generate
open RecipeWorkshop.xcodeproj
```

Choose the RecipeWorkshop scheme and an installed iOS simulator. Signing is
disabled by default; the bundle identifier is a local placeholder.
`Resources/Assets.xcassets` and **only** `../shared/catalog.json` are copied
into the app. The synthetic catalog is a UI test runner resource, never an
application resource.

The legacy adaptive layout can be built with Xcode 16 / Swift 6.0 or later.
The optional native Duo branch requires a toolchain with **Swift 6.3+ and
the iOS 27.1+ SDK**, with a runtime availability check for iOS 27.1. A new
compiler paired with an older SDK is not a supported combination for that
branch. The XcodeGen `xcodeVersion` field is a project compatibility setting,
not evidence that Xcode was run here.

## Cookbook v1 UI (direction A)

- Porcelain/vermilion light and dark surfaces, serif recipe headings, explicit
  catalog time/yield, and a typography-led editorial layout when a local photo
  is absent or unavailable. `summary` is shown only when supplied.
  `photo` must be a bundled `recipe_[a-z0-9_]{1,64}` asset name, strictly matched.
  There is no network image loader, private-gallery access, imported design
  photography, or placeholder food. This slice adds no photo assets.
- Today, Explore and Saved with native navigation, controls and sheets.
  Selection replaces the entire shelf and tabs with one full-width recipe.
  The persisted `browse` tab value remains compatible; its displayed name is
  now Explore.
- Today uses the current local meal, immediately on foreground/clock/timezone
  changes and at `Meal.nextBoundary`, without minute polling. Its meal menu
  applies immediately, separately from draft time/diet filters. Manual meal,
  15/30/45/60-minute limits and dietary filters persist. Today displays at most
  three matches; its filter metric counts the whole matching set.
- Explore and Saved each keep independent meal choices, time/diet filters
  and searches, including across recipe takeovers and relaunch. Both start
  with all meals and pantry staples, regardless of Today's meal. An explicit
  shelf meal restricts only that shelf. Time and all selected dietary labels
  apply together. Dietary labels are not inferred or allergy guarantees.
- Expanded content uses available width, not a device model. At 760 points
  and above, related panes appear without an artificial hinge gutter.
  Accessibility text sizes use the compact fallback.
- Recipe ingredients and method stack on compact windows and scroll
  independently side by side when expanded. Recipe-detail ingredients can be
  checked before starting; those checks persist locally and carry into Cook.
  During an active session, detail and cooking share the same checklist.
  Checks never transfer to a different recipe snapshot. Save actions use hearts.
- Cooking uses a high-contrast charcoal/cream/gold palette with large sans-serif
  instructions, current step, next-step preview and a saved ingredient checklist.
  When `stepIngredients` is supplied, current-step ingredients are displayed and
  the original full checklist highlights those indices. An explicitly empty
  step list remains empty. Missing or malformed snapshot metadata falls back
  to the full checklist; no quantities, timings or associations are guessed.
  Previous/Next never auto-advance. A new recipe requires confirmation before
  replacing another cooking session. Today and Saved offer direct resume.
- Time/diet filters have a separate draft: Apply commits; Close discards. Reset
  changes only the draft time/diet choices, never the instant meal selection.
  The match count belongs to the originating shelf (Saved counts bookmarks).
  Other shelf controls are disabled while the wide draft editor is open.
  That draft stays in the root view while switching between a compact sheet and the
  expanded editor.
- Favorites retain unavailable recipe names after catalog changes. An active
  cooking session and selected recipe keep snapshots rather than changing
  underneath the cook.
- **Write a recipe** remains available with or without catalog matches.
  Contribution fields save on-device. Compact editing has an explicit Preview;
  expanded editing shows a live preview beside the fields. Review separates
  optional private contact/credit from required publication permission.
  No recipe time, yield, dietary tags or step associations are invented for drafts.
  Title, ingredients, method and publication permission are required;
  contact and credit are optional.
  Send is explicit, online-only and confirmed. Failed sends retain the same
  draft ID for idempotent retries. A receipt appears only after core service
  acknowledgement; sending does not publish to the catalog.
- Settings has diagnostics consent, **off by default**. Only allowlisted
  coarse actions/outcomes can enter a 100-event local queue. Explicit sends
  contain at most 25 events; no background sending or retry. Opt-out clears
  the queue and attempts to cancel an active send. Already-received data
  cannot be recalled. Queue overflow during a send preserves unsent data,
  but may cause duplicate coarse events on a later explicit retry.

State and the validated catalog cache are written atomically to Application
Support, excluded from backup, with iOS file protection until first unlock.
This is not an encrypted vault. Storage errors remain visible; an unreadable
state file is not silently overwritten. Settings offers an explicit reset.

## Published recipes and synthetic demonstrations

The [website export](../README.md#website-catalog) is bundled for offline use.
An empty meal shows separately labeled alternatives, not invented meal matches.
Normal installs fetch `https://recipeworkshop.in/catalog/v1/recipes.json` on
launch or foreground at most once every six hours, or manually from Explore.
Requests are read-only. The app never sends drafts or diagnostics to that URL.
Edits to recipe posts reach installed apps without an app release.

For a **Debug simulator only**, after installing/running the app once,
copy the separately maintained `../shared/catalog.demo.json` into its
Application Support directory and launch with an explicit argument:

```sh
# Run from app/ios on the Mac hosting the booted simulator.
APP_DATA="$(xcrun simctl get_app_container booted local.recipeworkshop.prototype data)"
mkdir -p "$APP_DATA/Library/Application Support/RecipeWorkshop"
cp ../shared/catalog.demo.json "$APP_DATA/Library/Application Support/RecipeWorkshop/catalog.demo.json"
# Stop the app first if already running, then:
xcrun simctl launch booted local.recipeworkshop.prototype --demo-catalog
```

This mode shows a conspicuous synthetic-data label, uses a separate
`state.demo.json`, and disables refresh. It never writes synthetic recipes
into the ordinary catalog cache. Release builds ignore the launch argument
and never read the demo fixture. To return to the approved seed, relaunch
without the argument.

## Local test service only

**Debug builds only:** More → Settings → Development → enter
`http://127.0.0.1:18787`, then choose **Use local test service**.
The local Worker must already be running on the simulator host. This UI
does not start it. Use synthetic submission/contact data for testing.

- Contribution: explicit POST `/v1/submissions`.
- Diagnostics: explicit POST `/v1/events`, only with consent.
- Catalog: explicit GET `/catalog/v1/recipes.json` from Refresh.

Configuration rejects HTTPS, non-loopback hosts, hostnames (including
`localhost`), missing/invalid ports, credentials, paths, queries and fragments.
Both transports reject redirects. ATS permits HTTP only for the loopback
address, not arbitrary remote loads. **Release UI cannot configure a submission
or diagnostics endpoint.** The fixed HTTPS recipe feed is independent.

On a physical iPhone, `127.0.0.1` means that phone, not this Linux host or
the Mac. No forwarding, SSH, remote endpoint or production configuration
has been set up.

`CatalogTransport` is injectable and its local implementation streams at
most 2 MB with a timeout. The complete response must pass `Catalog.load`
before the cache is atomically replaced. Older revisions and altered content
under the same revision are rejected. Failure keeps the last good catalog,
favorites and cooking snapshot.

## Duo and tabletop

`CookingView` includes a compiler- and runtime-guarded implementation using
Apple's documented APIs:

- [`ArrangementView`](https://developer.apple.com/documentation/swiftui/arrangementview)
- [`GeometryProxy.reservedRegions`](https://developer.apple.com/documentation/swiftui/reservedregion)
- [`SplitArrangementViewStyle`](https://developer.apple.com/documentation/swiftui/splitarrangementviewstyle)

An active horizontal division uses the native split arrangement: current
step above, checklist and explicit cooking controls below. Expanded
landscape keeps the full checklist on the left and step/controls on the right.
The step panel displays only supplied current-step ingredients. Compact
content offers an expandable full checklist when step mappings exist and an
immediately visible full-list fallback when they do not.

Verify reserved-region behavior across cover → inner → cover transitions,
tabletop, VoiceOver and large text on hardware. Older SDKs have width-based
layout only, not hardware posture detection. Other screens
currently use available width and system safe areas, not custom reserved-
region placement. Exact scroll-anchor restoration across layout-branch
changes is not implemented.

## Validation

Run the portable policy suite from repository root:

```sh
swift test --package-path app/ios --scratch-path app/ios/.build
swift test --package-path app/ios --scratch-path app/ios/.build -c release
find app/ios/Sources app/ios/Tests app/ios/UITests -name '*.swift' -print0 | xargs -0 swiftc -frontend -parse
find app/ios/Sources app/ios/Tests app/ios/UITests -name '*.swift' -print0 | xargs -0 swiftc -frontend -parse -D DEBUG
find app/ios/Sources app/ios/Tests app/ios/UITests -name '*.swift' -print0 | xargs -0 swiftc -frontend -parse -D DEBUG -target arm64-apple-ios17.0-simulator
```

Policy tests cover automatic/manual filtering, dietary AND
semantics, independently scoped filter drafts, legacy-state migration, shelf
search/filter and snapshot/draft round trips, supplied/empty/malformed step
ingredient mappings, strict local photo names (including newline rejection),
review field limits and separate permission, recipe-detail → Cook checklist
handoff and snapshot isolation, cooking bounds/checklist,
default-off consent, bounded batches, opt-out/overflow races, restored-event
sanitization and rejection of remote endpoints before networking.
Parsing alone does not type-check SwiftUI, UIKit or XCTest against the Apple SDK.

### Native simulator coverage

`BetaSmokeTests/testFirstLaunchDoesNotRequireAnAccountAndFiltersWork`
uses the bundled website catalog, instant meal selection, filter cancel/apply,
independent tabs and relaunch.

`BetaSmokeTests/testPrivateDraftPreviewReviewAndRelaunchKeepSendingGated`
covers draft entry/preview/review with disabled Send and draft restoration.
`BetaSmokeTests/testPrivacyDiagnosticsAreOptionalAndDefaultOff` covers the
optional default-off switch. These are separate tests to keep individual
runs short; each UI test sets `executionTimeAllowance = 240` for hosted runners.

`BetaSmokeTests/testSyntheticCookingFavoriteChecklistAndStepSurviveRelaunch`
loads **only the UI-test runner's** `catalog.demo.json` using
`Bundle(for: BetaSmokeTests.self)` and explicit UTF-8. It requests the dark
appearance using XCTest and restores the previous setting. It covers the
recipe takeover, heart persistence, recipe-detail checklist handoff,
supplied current-step ingredients, checklist, next step, relaunch and Saved
resume. After resuming, it checks the step and ingredients on a landscape
iPhone 18 Pro and the portrait Duo cover. The model check is test-only;
app layout uses available space. It never submits or refreshes.

Every test generates a fresh UUID `RECIPEWORKSHOP_UI_TEST_SESSION`; state and
catalog-cache filenames are isolated per test and reused only on that test's
relaunch. The synthetic test also supplies `RECIPEWORKSHOP_UI_TEST_CATALOG`
(maximum 32 KiB). Both hooks are compiled only for **Debug simulators**.
The fixture must remain a resource of **RecipeWorkshopUITests only**, never
the application or Release bundle. Ordinary runs and the existing explicit
demo-file workflow are unchanged.

All four smokes use stable identifiers and keep named `XCTAttachment` screenshots
for the cookbook, filters, draft preview/review, privacy, recipe, guided
step, restored checklist, Saved resume and layout in the `.xcresult`.
On an Xcode 27.2 Mac with XcodeGen 2.46.0 and both simulator runtimes,
run each destination separately from the repository root:

```sh
RUNNER_TEMP="$(mktemp -d)" bash ci/ios-checks.sh phone
RUNNER_TEMP="$(mktemp -d)" bash ci/ios-checks.sh duo
```

Review the screenshots before distribution. The automated tests do not drive physical
posture transitions, VoiceOver, or local network permission prompts.
