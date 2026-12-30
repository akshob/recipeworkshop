"""Stable Actions display names shared by release and timing consumers."""

IOS_JOBS = {"phone": "iOS iPhone", "duo": "iOS Duo"}
NATIVE_JOBS = frozenset((*IOS_JOBS.values(), "Android"))
REQUIRED_JOBS = NATIVE_JOBS | {"Checks", "Catalog", "Website", "Worker", "Release checks"}
LANE_JOBS = {
    "ios": frozenset(IOS_JOBS.values()),
    "android": frozenset({"Android"}),
    "catalog": frozenset({"Catalog"}),
    "website": frozenset({"Website"}),
    "worker": frozenset({"Worker"}),
}
# The routing and policy control jobs themselves must really pass.
RUNNER_GAP_JOBS = REQUIRED_JOBS - {"Checks", "Release checks"}
HOSTED_LABELS = {
    name: ["xcode-27"] if name in IOS_JOBS.values() else ["ubuntu-24.04"]
    for name in REQUIRED_JOBS
}
