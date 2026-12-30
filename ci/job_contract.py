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
    name: ["ubuntu-24.04"] for name in REQUIRED_JOBS
}
PR_HOSTED_LABELS = {
    name: ["xcode-27"] if name in IOS_JOBS.values() else ["ubuntu-24.04"]
    for name in REQUIRED_JOBS
}


def hosted_labels(name, event):
    """Expected runner labels for this workflow event; unknown events fail closed."""
    if name not in REQUIRED_JOBS or event not in ("push", "pull_request"):
        raise ValueError("Unknown job or workflow event for hosted runner evidence")
    return (HOSTED_LABELS if event == "push" else PR_HOSTED_LABELS)[name]
