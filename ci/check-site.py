#!/usr/bin/env python3
"""Offline Pages build checks. No change to deployment or Pages configuration."""
from pathlib import Path
from html.parser import HTMLParser
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app/shared"))
from export_catalog import published_posts


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href", "")
            self.paths.add(urlsplit(href).path)


def check(destination, posts=Path("_posts")):
    site = Path(destination)
    for forbidden in ("app", "app-designs", "ci", ".github", ".git", "plan.md", "vendor/bundle"):
        if (site / forbidden).exists():
            raise ValueError(f"Non-site material leaked into Pages: {forbidden}")
    for page in ("index.html", "recipes/index.html"):
        if not (site / page).is_file() or "<html" not in (site / page).read_text():
            raise ValueError(f"Missing rendered {page}")
    links = Links()
    links.feed((site / "recipes/index.html").read_text())
    for post, _, _ in published_posts(posts):
        match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})-(.+)\.md", post.name)
        if not match:
            continue
        suffix = "/" + "/".join(match.groups()) + "/"
        matches = [path for path in links.paths if path.endswith(suffix)]
        if len(matches) != 1:
            raise ValueError(f"Recipe index/link regression: {post.name}")
        page = site / matches[0].lstrip("/") / "index.html"
        if not page.is_file() or not all(
            heading in page.read_text() for heading in ("Ingredients", "Directions")
        ):
            raise ValueError(f"Missing rendered recipe body: {post.name}")


if __name__ == "__main__":
    check(sys.argv[1])
    print("Pages recipe index, post links and native-source exclusion checked")
