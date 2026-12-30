"""Export published vegetarian recipe posts without executing site templates."""

import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
import re

from markdown_it import MarkdownIt
import yaml


def published_posts(posts: Path):
    """Yield publicly visible dated recipe posts in the same order as Pages."""
    now = datetime.now(timezone.utc)
    for path in sorted(posts.glob("*.md")):
        filename = re.fullmatch(r"(\d{4}-\d{2}-\d{2})-(.+)\.md", path.name)
        if not filename:
            continue
        pieces = re.split(r"(?m)^---[ \t]*\r?$", path.read_text(encoding="utf-8"), maxsplit=2)
        if len(pieces) != 3 or pieces[0].strip():
            raise ValueError(f"{path.name}: missing YAML front matter")
        try:
            post = yaml.safe_load(pieces[1])
        except yaml.YAMLError:
            raise ValueError(f"{path.name}: invalid YAML front matter") from None
        if not isinstance(post, dict):
            raise ValueError(f"{path.name}: expected a mapping")
        if post.get("published", True) is False or "recipe" not in post:
            continue
        when = post.get("date", filename[1])
        if isinstance(when, str):
            when = datetime.fromisoformat(when.replace("Z", "+00:00"))
        if isinstance(when, datetime):
            if (when if when.tzinfo else when.replace(tzinfo=timezone.utc)) > now:
                continue
        elif not isinstance(when, date):
            raise ValueError(f"{path.name}: invalid publication date")
        elif when > now.date():
            continue
        yield path, filename[2], post


def approved_recipes(posts: Path) -> list[dict]:
    recipes = []
    seen = set()
    for path, slug, post in published_posts(posts):
        record = post.get("app_catalog", {})
        if not isinstance(record, dict) or type(record.get("approved", True)) is not bool:
            raise ValueError(f"{path.name}: app_catalog.approved must be a boolean")
        if not record.get("approved", True) or post.get("vegetarian", True) is False:
            continue
        website = post["recipe"]
        if not isinstance(website, dict):
            raise ValueError(f"{path.name}: invalid recipe")
        if website.get("vegetarian", True) is False:
            continue
        record.setdefault("id", slug)
        record.setdefault("role", "main" if record.get("meals") else "dish")
        record.setdefault("meals", [])
        record.setdefault("diets", [])
        if "minutes" not in record:
            total = 0
            for field in ("prep", "cook"):
                duration = str(website.get(field, "0 minutes")).strip()
                match = re.fullmatch(r"([0-9]+)\s*(min(?:ute)?s?|hours?|hrs?)?", duration, re.I)
                if not match:
                    raise ValueError(f"{path.name}: specify app_catalog.minutes for nonstandard {field}")
                total += int(match[1]) * (60 if (match[2] or "").lower().startswith("h") else 1)
            record["minutes"] = total
        required = {"id", "role", "meals", "minutes", "diets"}
        optional = {"credit", "summary", "photo", "stepIngredients"}
        if set(record) - required - optional - {"approved"}:
            raise ValueError(f"{path.name}: unknown app_catalog fields")
        title = post.get("title")
        limits = {"breakfast", "lunch", "dinner"}
        supported_diets = {"vegan", "dairy-free", "gluten-free"}

        def fail(field):
            raise ValueError(f"{path.name}: invalid {field}")

        def nonempty(value):
            return isinstance(value, str) and bool(value.strip())

        for field, values in (("meals", limits), ("diets", supported_diets)):
            entries = record[field]
            if (not isinstance(entries, list) or
                    any(not isinstance(x, str) or x not in values for x in entries) or
                    len(entries) != len(set(entries))):
                fail(field)
        if not nonempty(title) or not nonempty(website.get("servings")):
            fail("title or servings")
        if type(record["minutes"]) is not int or record["minutes"] <= 0:
            fail("minutes")
        if record["role"] not in ("main", "dish", "accompaniment", "pantry") or (
            bool(record["meals"]) != (record["role"] == "main")
        ):
            fail("role or meals")
        lists = {}
        for field, source, kind in (
            ("ingredients", "ingredients_markdown", "bullet_list"),
            ("steps", "directions_markdown", "ordered_list"),
        ):
            try:
                lists[field] = plain_items(website.get(source), kind)
            except ValueError:
                fail(source)
        key = record["id"]
        if (not isinstance(key, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,79}", key)
                or key.startswith("demo-") or key in seen):
            fail("id")
        for field in ("credit", "summary"):
            if field in record and not nonempty(record[field]):
                fail(field)
        if "photo" in record and (
            not nonempty(record["photo"]) or not re.fullmatch(r"recipe_[a-z0-9_]{1,64}", record["photo"])
        ):
            fail("photo")
        if "stepIngredients" in record:
            mapping = record["stepIngredients"]
            if not isinstance(mapping, list) or len(mapping) != len(lists["steps"]):
                fail("stepIngredients")
            for indices in mapping:
                if (not isinstance(indices, list) or
                        any(type(i) is not int or not 0 <= i < len(lists["ingredients"]) for i in indices) or
                        len(set(indices)) != len(indices)):
                    fail("stepIngredients")
        seen.add(key)
        recipes.append(
            {k: record[k] for k in sorted(required | (optional & record.keys()))} |
            {"title": title, "servings": website["servings"], **lists}
        )
    return recipes


def plain_items(source, kind):
    if not isinstance(source, str):
        raise ValueError("expected Markdown")
    tokens = MarkdownIt().parse(source)
    # A blog title paragraph may precede the list; only its list items belong in the app.
    if [token.type for token in tokens[:3]] == ["paragraph_open", "inline", "paragraph_close"]:
        tokens = tokens[3:]
    if not tokens or tokens[0].type != f"{kind}_open" or tokens[-1].type != f"{kind}_close":
        raise ValueError("expected one flat list")
    entries = tokens[1:-1]
    items = []
    for offset in range(0, len(entries), 5):
        item = entries[offset:offset + 5]
        if [token.type for token in item] != [
            "list_item_open", "paragraph_open", "inline", "paragraph_close", "list_item_close"
        ]:
            raise ValueError("expected a simple list item")
        value = []
        for token in item[2].children or []:
            if token.type in {"text", "code_inline"}:
                if any(marker in token.content for marker in ("{{", "{%", "<", ">")):
                    raise ValueError("unsupported template or tag")
                value.append(token.content)
            elif token.type in {"softbreak", "hardbreak"}:
                value.append(" ")
            elif token.type not in {"em_open", "em_close", "strong_open", "strong_close", "link_open", "link_close"}:
                raise ValueError("unsupported markup")
        rendered = "".join(value).strip()
        if not rendered:
            raise ValueError("empty list item")
        items.append(rendered)
    if not items:
        raise ValueError("empty list")
    return items


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--posts", type=Path, default=Path("_posts"))
    parser.add_argument("--revision", type=int, required=True)
    args = parser.parse_args()
    if args.revision <= 0:
        parser.error("--revision must be positive")
    try:
        recipes = approved_recipes(args.posts)
        payload = json.dumps({"version": 1, "revision": args.revision, "recipes": recipes}, ensure_ascii=False, indent=2)
        if len(payload.encode("utf-8")) > 2_000_000:
            parser.error("catalog exceeds the app size limit")
    except ValueError as error:
        parser.error(str(error))
    print(payload)


if __name__ == "__main__":
    main()
