# Recipe Workshop — native Android v1

Offline-first Kotlin/Jetpack Compose app, minimum Android 8 (API 26), target/compile
API 35. No account, production endpoint, deployment, background sync, ads, or
device permissions beyond Internet. Android backup is disabled.

## Run and build

Requires Java 17 and Android SDK platform 35/build-tools 35.0.0. The official
Gradle 8.11.1 wrapper is included; AGP 8.9.2 and Kotlin 2.1.20 are pinned.
With the project-local tooling installed on this host, from the repository root:

```sh
export JAVA_HOME="$PWD/app/android/.tools/jdk"
export ANDROID_HOME="$PWD/app/android/.tools/sdk"
export GRADLE_USER_HOME="$PWD/app/android/.tools/gradle"
app/android/gradlew -p app/android :app:testDebugUnitTest :app:assembleDebug :app:assembleRelease :app:lintDebug --no-daemon --console=plain
```

Alternatively use your own Java 17/SDK installation. Tooling, caches, local
configuration and build outputs are ignored. Debug APK:
`app/build/outputs/apk/debug/app-debug.apk` relative to this folder.
Release output is **unsigned**; no signing or distribution setup is included.
Debug uses the separate `org.recipeworkshop.android.debug` application ID, keeping
its demo data and test receipts separate from release.

## Catalog and rights

The main asset task copies `../shared/catalog.json`, falling back to an empty
version-1/revision-1 catalog. Debug alone has a separate asset task/source set
that packages `../shared/catalog.demo.json` when present. Synthetic demo content
is labeled in the UI and is not included in release. No additional recipe
publication rights are assumed.

Schema: `{version:1, revision:positiveInteger, recipes:[{id,title,role,meals,
minutes,servings,ingredients,steps,diets}]}`. Yield/servings supports text and
legacy nonnegative integer values. Roles, meals and diets use lowercase
hyphenated tags (`dairy-free`, `gluten-free`). Empty catalogs and empty
ingredients/method arrays are supported without invented content.

Optional recipe fields are backwards-compatible:

* `summary: String?` supplies editorial description, never generated copy.
* `photo: String?` must match the **entire** `recipe_[a-z0-9_]{1,64}` name.
  Compose resolves a local drawable only; no URLs, filesystem paths, copied
  site photos or remote loading. Absent/missing drawables leave a strong
  typography-led layout, not a fake photo. No photo assets are added in this slice.
* `stepIngredients: [[Int]]?` links each step to zero-based indices in the
  **original** ingredient list. Count must equal the step count, indices must
  be in bounds, and a step cannot contain duplicate indices. An empty step
  list is valid. Invalid optional metadata rejects the whole catalog snapshot.
  Cooking shows the linked subset and highlights the full checklist; without
  links it uses the full list and never guesses quantities or associations.

Direction A uses porcelain/vermilion, serif editorial headings and real time/
yield. Follow system appearance or choose Light/Dark in Settings. Cooking always
uses a dark counter with warm controls; larger instructions are optional.

Today uses local time until its **separate instant meal picker** selects a meal.
Explore and Saved have independent search, meal categories and intersecting
time/diet filters. Legacy shared filter/search values migrate into each tab once,
without losing favorites, drafts or cooking snapshots. Filter edits survive
resizing/relaunch; Apply commits and Close/Back discards them. Reset changes only
draft time/diet choices. Search also matches the supplied ingredient text.
Selecting a recipe replaces the originating list. Wide recipe layouts show
ingredients/method; guided cooking shows an ingredient checklist/current step.
Actual separating/occluding hinges are respected without imposing a gutter on
continuous flat displays. Viable half-open horizontal postures place the step
above the fold and controls below it. Short windows and large text fall back to
scrollable single-pane content.

Navigation, the selected recipe snapshot, filters and their draft, scroll
positions, cooking step/checklist, favorites and submission draft persist
locally. An active recipe is a snapshot: refreshing the catalog never replaces
its instructions or resets cooking progress.
The session snapshot is independent of the recipe being browsed. Opening another
recipe (or checking its preview ingredients) never replaces the active step,
checks or ingredient-panel state. **Resume cooking** is available on both Today
and Saved, independently of the current catalog, search or filters. Starting a
different recipe requires **Replace and start** confirmation; dismissal, Back or
**Keep current session** leaves the existing session untouched. A pending
confirmation and both snapshots survive local state restoration. Legacy active
sessions are captured before their first navigation; completed sessions do not
offer Resume, and Cook again starts fresh.

The empty beta always offers **Write a recipe**. The in-app editor autosaves
locally, uses multiline ingredient/method fields and a live preview when wide,
then offers a separate review with optional contact/credit and explicit
publication permission. Compact review scrolls as one page. Back from review
returns to the editor. Saved provides draft and active-cooking return paths.
No send is enabled without an explicitly configured local Debug service.

## Explicit local service testing only

No URL is configured by default. To enable the owner's existing Worker on host
loopback port 18787 for **your own local Android emulator**, build Debug with:

```sh
app/android/gradlew -p app/android :app:assembleDebug \
  -PlocalSubmissionUrl=http://10.0.2.2:18787/v1/submissions \
  --no-daemon --console=plain
```

Only exact `localhost` or Android-emulator host `10.0.2.2` URLs are accepted.
Redirects, credentials in URLs, query strings, fragments, and other hosts are
rejected. Release ignores this property and has no configured service.
No device is selected, connected to, or installed onto by these commands.
The app derives only these sibling paths from the configured origin:

* `GET /catalog/v1/recipes.json`: explicit Browse refresh. Version/revision,
  field types, tags and every recipe are validated. A duplicate/invalid entry
  rejects the **whole** snapshot. Only newer valid revisions are durably cached.
  Failure keeps the previous catalog, favorites and active cooking snapshot.
* `POST /v1/submissions`: `{id,title,ingredients,steps,contact,credit,permission:true}`.
  Ingredients and steps are text. The lowercase UUID is stable across retries.
  UTF-8 byte limits after trimming: title 160, ingredients 4000, steps 6000,
  optional contact 254, optional credit 160. Explicit publication permission is
  required. Drafts are saved before sending and retained on failure. Only a
  200/201 response with a matching `{id}` followed by a successful local receipt
  write produces acknowledgement; 202 is not a durable receipt. Receipt does not
  imply publication.
* `POST /v1/events`: disabled unless the separate usage/reliability setting is
  explicitly opted into **and** the local Debug service is configured. Accepts
  the Worker's 204 acknowledgement. No production collection, identifiers,
  recipe text, contact data, event log, or retry queue exists.

The event boundary permits only platform `android` with:

| Name | Values |
| --- | --- |
| `catalog_refresh` | `success`, `unchanged`, `failure` |
| `filter_matches` | `zero`, `one`, `two`, `three_plus` |
| `recipe_open`, `cooking_start`, `cooking_finish` | `success` |
| `submission` | `success`, `failure` |

`SubmissionTransport`, `CatalogTransport`, `EventTransport`, and `submitDurably`
are injectable seams for local tests. Normal tests use ephemeral localhost
MockWebServer instances. To explicitly exercise the already-running local Worker
(writes a synthetic submission and an opted-in test event):

```sh
app/android/gradlew -p app/android :app:testDebugUnitTest \
  -PlocalWorkerTestUrl=http://localhost:18787/v1/submissions \
  --no-daemon --console=plain
```

The Worker integration test skips without that property. Compose UI tests run
under Robolectric API 35, not on physical hardware. Physical cover→inner→cover,
real half-open hinge reports, TalkBack order, IME behavior and performance still
require owner-run verification on an authorized device; JVM layout tests are
not evidence of device testing.

## Deterministic emulator UI smoke (CI / owner-run)

`smoke/emulator_smoke.py` is a short external Python 3/ADB accessibility driver,
not an instrumentation test class and not a mock UI. It uses the existing
Debug-only synthetic catalog. No special app reset activity, production seed,
service, account or photo assets are required. Driver logic has device-free
unit tests:

```sh
python3 -m unittest discover -s app/android/smoke -v
python3 app/android/smoke/emulator_smoke.py --help
```

For release-integration/CI: supply an already provisioned, booted and unlocked,
**disposable API 35 phone AVD**, e.g. AOSP or Google APIs x86_64 on an x86_64 host,
1080×2400 at density 420 (roughly 411×914 dp), default font size, portrait.
Software rendering (`-gpu swiftshader_indirect`) is sufficient. No Play account,
network service or test APK is needed; UI Automator is built into the image.
ARM hosts need a matching arm64-v8a image. Hosted CI creates a disposable
AVD and owns boot readiness, installation and emulator shutdown.

After building Debug with the command at the top, from the repository root,
on that explicitly authorized disposable AVD only:

```sh
export ANDROID_SERIAL=emulator-5554
app/android/.tools/sdk/platform-tools/adb -s "$ANDROID_SERIAL" install -r app/android/app/build/outputs/apk/debug/app-debug.apk
python3 app/android/smoke/emulator_smoke.py \
  --adb "$PWD/app/android/.tools/sdk/platform-tools/adb" \
  --replace-debug-state
```

Alternatively pass `--serial emulator-5554`. An explicit emulator serial (argument
or dedicated `ANDROID_SERIAL`) and `--replace-debug-state` are mandatory.
The driver never enumerates devices, refuses hardware serials and checks
`ro.kernel.qemu=1` before touching state. **The acknowledgment authorizes
`adb -s <serial> shell pm clear org.recipeworkshop.android.debug`**, which destroys
only that disposable Debug app’s data. It never clears Release. Do not use it
with anyone’s personal Debug installation.

The scenario launches normally, opens the visible meal picker, chooses Lunch
(so it is independent of clock/time zone), opens the real bundled demo recipe,
saves through the visible UI, waits for a durable SharedPreferences favorite and
recipe snapshot, then uses **`am force-stop` and `am start`** (not activity
recreation and not another reset) to verify the recipe/save state and Saved
shelf. Text targets and accessibility bounds drive taps/scrolls. Missing UI,
disabled controls, lost state or a timeout fail the process with a nonzero exit.
The driver force-stops its app and removes its UI dump on completion/failure.

## Local validation

The project-local Java 17/Gradle/SDK command at the top builds Debug and unsigned
Release and runs all JVM tests plus lint without any local-service properties.
From `app/android/`, see JUnit XML in `app/build/test-results/testDebugUnitTest/`
and `app/build/reports/lint-results-debug.txt`. Tests cover strict optional metadata,
legacy state migration, independent tabs, instant meal choice, draft
editor/review/empty state, dark theme, linked/absent ingredient mapping,
checklist progress, large-text controls and simulated tabletop continuity.
Service-failure/durable-receipt tests still use ephemeral localhost servers.
The opt-in already-running Worker integration test skips without its property.

No emulator or physical device is accessed by the JVM/build commands.
To exercise cooking continuity and the adaptive layouts in isolation:

```sh
app/android/gradlew -p app/android :app:testDebugUnitTest \
  --tests '*ModelTest' --tests '*AdaptiveUiTest' --no-daemon --console=plain
```

Regressions cover browse-without-replacement, isolated preview checks, restored
legacy sessions, snapshot stability after catalog changes, Today/Saved Resume
with an empty catalog and nonmatching filters, confirmation cancellation and
restoration, explicit replacement, same-session continuation, completed
sessions and a recipe with no method.
