#!/usr/bin/env python3
"""Read-only, bounded App Store Connect processing monitor for one exact build."""
import json
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

ORIGIN = "https://api.appstoreconnect.apple.com"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("ASC redirect rejected; authorization must not leave the API origin")


def api_reader(key, key_id, issuer):
    # Established JWT implementation, not hand-written cryptography.
    import jwt
    opener = urllib.request.build_opener(NoRedirect)

    def get(path):
        if not path.startswith("/v1/") or urllib.parse.urlsplit(path).netloc:
            raise ValueError("Unexpected ASC API path")
        now = int(time.time())
        token = jwt.encode(
            {"iss": issuer, "iat": now, "exp": now + 300, "aud": "appstoreconnect-v1"},
            Path(key).read_text(), algorithm="ES256", headers={"kid": key_id, "typ": "JWT"},
        )
        request = urllib.request.Request(
            ORIGIN + path, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            method="GET",
        )
        try:
            with opener.open(request, timeout=20) as response:
                body = response.read(2_000_001)
                if len(body) > 2_000_000:
                    raise ValueError("Oversized ASC response")
                return json.loads(body)
        except urllib.error.HTTPError as error:
            # Never include response bodies or JWTs in logs. Auth failures are terminal.
            if error.code == 429 or 500 <= error.code < 600:
                raise ConnectionError(f"Transient ASC HTTP {error.code}") from None
            raise ValueError(f"ASC HTTP {error.code}; processing not verified") from None
        except urllib.error.URLError:
            raise ConnectionError("ASC unavailable") from None

    return get


def exact_build(payload, version, build):
    records = payload.get("data")
    if not isinstance(records, list) or len(records) > 1 or payload.get("links", {}).get("next"):
        raise ValueError("Ambiguous/truncated exact-build response")
    if not records:
        return None
    record = records[0]
    attrs = record["attributes"]
    if attrs.get("version") != build or not record.get("id"):
        raise ValueError("ASC returned a different build")
    pre_id = record["relationships"]["preReleaseVersion"]["data"]["id"]
    prereleases = [
        item for item in payload.get("included", [])
        if item.get("type") == "preReleaseVersions" and item.get("id") == pre_id
    ]
    if len(prereleases) != 1 or (
        prereleases[0]["attributes"].get("version") != version
        or prereleases[0]["attributes"].get("platform") != "IOS"
    ):
        raise ValueError("ASC marketing version/platform differs from the uploaded candidate")
    if attrs.get("expired") is not False:
        raise ValueError("Build is expired or availability is unknown")
    if attrs.get("buildAudienceType") != "INTERNAL_ONLY":
        raise ValueError("ASC did not confirm an internal-only build")
    state = attrs.get("processingState")
    if state in ("FAILED", "INVALID"):
        raise ValueError(f"Apple processing failed: {state}")
    if state not in ("PROCESSING", "VALID"):
        raise ValueError("Unknown ASC processing state")
    return record


def monitor(*, app_id, bundle_id, version, build, key=None, key_id=None, issuer=None,
            report=None, get=None, sleep=time.sleep, clock=time.monotonic,
            attempts=40, interval=30):
    if not (1 <= attempts <= 40 and 0 <= interval <= 30):
        raise ValueError("Processing monitor bound exceeded")
    get = get or api_reader(key, key_id, issuer)
    deadline = clock() + 1200
    app = get(f"/v1/apps/{app_id}")
    if app.get("data", {}).get("id") != app_id or (
        app.get("data", {}).get("attributes", {}).get("bundleId") != bundle_id
    ):
        raise ValueError("ASC app record does not match the candidate bundle ID")
    query = urllib.parse.urlencode({
        "filter[app]": app_id, "filter[version]": build,
        "filter[preReleaseVersion.version]": version,
        "filter[preReleaseVersion.platform]": "IOS",
        "include": "preReleaseVersion", "limit": "2",
    })
    for attempt in range(attempts):
        if clock() + 20 >= deadline:  # Leave room for the request's 20-second timeout.
            break
        try:
            record = exact_build(get("/v1/builds?" + query), version, build)
        except (ConnectionError, TimeoutError):
            record = None
        if record and record["attributes"]["processingState"] == "VALID":
            result = dict(
                app_id=app_id, bundle_id=bundle_id, version=version, build=build,
                asc_build_id=record["id"], processing="VALID", audience="INTERNAL_ONLY",
                tester_installation="not verified",
            )
            if report:
                Path(report).write_text(json.dumps(result, indent=2) + "\n")
            print(f"Apple processing VALID: {version} ({build}), internal-only; tester install not verified")
            return result
        if attempt + 1 < attempts:
            sleep(min(interval, max(0, deadline - clock())))
    raise ValueError("Timed out waiting for the exact internal-only ASC build (maximum 20 minutes)")
