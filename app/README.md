# Recipe Workshop apps

The website continues to publish from the repository root. Jekyll excludes
`app/`. iOS and Android share the JSON catalog format, not runtime code.

Today opens without setup or sign-in. The meal menu takes effect immediately;
time and dietary filters change only when applied. Explore and Saved remain
usable without the local service. A selected recipe replaces the suggestions;
ingredients and method sit side by side when there is room. Cooking keeps the
current step and ingredient checklist as the layout changes.

## Website catalog

Publishing a vegetarian recipe on the site makes it available for app distribution.
The site is the source of truth. Add a dated `_posts/YYYY-MM-DD-slug.md` using
the existing `recipe` fields. Keep the slug stable for favorites, or set
`app_catalog.id` to its original value after renaming. Use ordinary Markdown
bullets for ingredients and an ordered list for directions. Supply servings
and a prep/cook duration in whole minutes or hours (or `app_catalog.minutes`).
Non-recipes, unpublished or future posts, `vegetarian: false` and the legacy
`app_catalog.approved: false` opt-out are excluded. Submissions and drafts are
not posts; they still need editorial review. Site images are not republished.

Without `app_catalog`, a recipe appears as a dish in Explore with no inferred
meals or dietary tags. Use `role: pantry` for staples, or assign meals for Today:

```yaml
app_catalog:
  role: main
  meals: [lunch, dinner]
```

Each Pages build renders `https://recipeworkshop.in/catalog/v1/recipes.json`
from `site.posts`. Its revision counts seconds since January 2020 UTC. The
website job checks the rendered recipe list against the Python export. A
post-only update does not require editing an app or uploading a new build.
Release apps check on foreground at most every six hours and offer manual
refresh. A failed or invalid download keeps the last usable offline copy.
Explore lists all recipes by default. When there is no matching meal, Today
distinguishes alternatives from actual meal suggestions and retains diet and
time limits.

### Optional Cookbook metadata

Reviewed `app_catalog` metadata may include a short `summary`, a `photo` key
for a rights-cleared local asset (`recipe_` followed by up to 64 lowercase
letters, digits or underscores), and `stepIngredients`. Each entry of
`stepIngredients` is an array of zero-based ingredient indices for the
corresponding method step. For example, `[[0, 2], [1], []]` maps three steps
to a list of at least three ingredients. No amounts are guessed. Older recipes
without links or local artwork use the full ingredient list and text layout.

## Local development

- [iOS](ios/README.md): generate the Xcode project and launch a simulator.
- [Android](android/README.md): build the APK and configure the emulator's
  loopback connection.
- `shared/catalog.json` is a generated offline snapshot for app releases.
  `shared/catalog.demo.json` is a development-only fixture, never release data.
- Swift domain checks: `swift test --package-path app/ios-core` from the root.
- For a native release, regenerate the seed if posts have changed. Use a new
  increasing seed revision below the current website revision and verify parity
  before signing. Never edit generated recipe text by hand.
- No Cloudflare account or credentials are needed to run the local service.

```sh
python3 -m pip install -r app/shared/requirements.txt
python3 app/shared/export_catalog.py --revision 2 > app/shared/catalog.json.new && \
  mv app/shared/catalog.json.new app/shared/catalog.json
python3 ci/catalog-check.py
```

```sh
cd app/worker
npm ci
npm test
CI=1 WRANGLER_SEND_METRICS=false npx wrangler d1 migrations apply recipeworkshop-local --local
WRANGLER_SEND_METRICS=false npm run dev -- --port 18787
```

Use Node 22 for the SQLite-backed tests. The Worker only accepts local origins,
and the D1 database ID is a placeholder. Use synthetic data in development.
Its local-only `/catalog/v1/recipes.json` route serves a newer demo snapshot
to exercise refresh and offline caching without publishing the real feed.
Do not deploy this configuration. The submission API returns a receipt only
after storing the record. A repeated ID with different content is rejected.
There is no public submission list, read API, or automatic publish action.

The metrics intake aggregates allowlisted events by day and platform. It never
accepts submission data, recipe identifiers, free text, or installation IDs.
Apps ask permission separately from submission and do not contact the service
in production. Approved retention, deletion, anti-abuse/spending controls,
privacy terms, and dedicated resources are required before live activation.

| Local endpoint | Request and result |
| --- | --- |
| `GET /catalog/v1/recipes.json` | Returns the synthetic catalog snapshot for testing offline cache replacement. |
| `POST /v1/submissions` | A client-generated UUID, title, ingredients, steps, `permission: true`, and optional contact and credit. Returns `200` with the matching ID after storage; a changed payload with the same ID returns `409`. |
| `POST /v1/events` | Up to 25 events with `platform`, `name`, and `value`. Returns `204` after incrementing the daily aggregates. Do not retry automatically: the server does not retain individual event IDs for deduplication. |

Allowed events are `catalog_refresh` (success, unchanged, failure),
`filter_matches` (zero, one, two, three_plus), `recipe_open`, `cooking_start`,
`cooking_finish` (success), and `submission` (success, failure).

## Checks and beta delivery

The [CI workflow](../.github/workflows/ci.yml) routes pull requests by changed
path. The checks for iOS and Android are independent; shared app inputs check
both. A push to `main` checks **all** lanes including the site, catalog and
local Worker tests. The workflow does not publish a beta or provision services.

To exercise the local CI rules and catalog checks, from the repository root:

```sh
python3 -m unittest discover -s ci -p 'test_*.py'
python3 -m unittest discover -s app/shared
python3 ci/catalog-check.py
```

The [internal TestFlight workflow](../.github/workflows/testflight.yml) is
manual. An exact main push is required. GitHub-confirmed runner acquisition
failures are reported as missing coverage, not test failures or passes.
If GitHub cannot schedule the upload itself, the owner can run the same
release checks and internal-only export on a [trusted Mac](ios/README.md#trusted-mac-fallback).

## Still gated

- Live submissions and metrics: obtain scoped Cloudflare access and approve
  retention, spend limits, privacy disclosures, and the private review process.
- Native verification: use Xcode with the current iPhone Duo SDK and
  representative Android emulator/device windows. Browser mockups and portable
  tests do not establish native visual or posture fidelity.
