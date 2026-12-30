#!/usr/bin/env python3
"""Verify modern xcresult test trees contain real passing unit and UI cases."""
import json
import subprocess
import sys
from urllib.parse import unquote, urlsplit

REQUIRED = {
    "RecipeWorkshopUITests": (
        "BetaSmokeTests/testFirstLaunchDoesNotRequireAnAccountAndFiltersWork",
        "BetaSmokeTests/testSyntheticCookingFavoriteChecklistAndStepSurviveRelaunch",
    ),
    "RecipeWorkshopTests": (
        "WorkshopPolicyTests/testStateRoundTripPreservesNavigationDraftFiltersAndCookingSnapshot",
    ),
}


def check(tree):
    found = {target: [] for target in REQUIRED}

    def walk(node):
        if isinstance(node, list):
            for child in node:
                walk(child)
        elif isinstance(node, dict):
            if node.get("nodeType") == "Test Case":
                url = urlsplit(node.get("nodeIdentifierURL", ""))
                label = unquote(url.path).removesuffix("()")
                if url.scheme != "test" or url.netloc != "com.apple.xcode":
                    raise ValueError("Missing or unexpected exact test case URL")
                if node.get("result") != "Passed":
                    raise ValueError(f"Non-passing test case: {label}")
                for target in found:
                    if f"/{target}/" in label:
                        found[target].append(label)
            for key, child in node.items():
                if isinstance(child, (dict, list)):
                    walk(child)

    walk(tree)
    for target, methods in REQUIRED.items():
        for method in methods:
            if not any(label.endswith(f"/{target}/{method}") for label in found[target]):
                raise ValueError(f"Missing real passing required case: {target}/{method}")
    return {target: len(cases) for target, cases in found.items()}


if __name__ == "__main__":
    tree = json.loads(subprocess.check_output(
        ["xcrun", "xcresulttool", "get", "test-results", "tests", "--path", sys.argv[1]],
        text=True,
    ))
    print(f"{sys.argv[1]}: {check(tree)}")
