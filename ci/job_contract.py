"""Stable Actions display names shared by release and timing consumers."""

IOS_JOBS = {"phone": "iOS iPhone", "duo": "iOS Duo"}
NATIVE_JOBS = frozenset((*IOS_JOBS.values(), "Android"))
REQUIRED_JOBS = NATIVE_JOBS | {"Checks", "Catalog", "Website", "Worker", "Release checks"}
