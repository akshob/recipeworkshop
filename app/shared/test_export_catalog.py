import tempfile
import unittest
from pathlib import Path

from export_catalog import approved_recipes


POST = """---
title: Synthetic recipe
app_catalog:
  approved: true
  id: sample
  role: main
  meals: [lunch]
  minutes: 20
  diets: [vegan]
recipe:
  servings: 2 servings
  ingredients_markdown: |
    **Synthetic recipe**

    * Sample ingredient
  directions_markdown: |
    1. Sample step
---
Website text must not be exported.
"""


class ExportCatalogTests(unittest.TestCase):
    def test_site_publication_defaults_to_an_unclassified_dish_without_diet_claims(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            recipe = POST.split('recipe:\n', 1)[1]
            post = '---\ntitle: A new recipe\nrecipe:\n  prep: 10 minutes\n  cook: 1 hour\n' + recipe
            (root / '2020-02-28-new-dish.md').write_text(post)
            item, = approved_recipes(root)
            self.assertEqual(item['id'], 'new-dish')
            self.assertEqual(item['minutes'], 70)
            self.assertEqual(item['role'], 'dish')
            self.assertEqual(item['meals'], [])
            self.assertEqual(item['diets'], [])
            self.assertNotIn('photo', item)

    def test_drafts_future_posts_and_non_recipes_are_not_published(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, body in (
                ('_defaults.md', POST), ('private-draft.md', POST),
                ('2020-01-01-hidden.md', POST.replace('title:', 'published: false\ntitle:')),
                ('2020-02-01-not-vegetarian.md', POST.replace('title:', 'vegetarian: false\ntitle:')),
                ('2020-03-01-notes.md', '---\ntitle: Editorial\n---\nHello'),
                ('2999-01-01-scheduled.md', POST),
                ('2020-01-02-scheduled.md', POST.replace('title:', 'date: 2999-01-01\ntitle:')),
            ):
                (root / name).write_text(body)
            self.assertEqual(approved_recipes(root), [])

    def test_demo_ids_and_unknown_durations_never_enter_the_seed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / '2020-01-01-example.md'
            path.write_text(POST.replace('id: sample', 'id: demo-example'))
            with self.assertRaisesRegex(ValueError, 'invalid id'):
                approved_recipes(path.parent)
            path.write_text(POST.replace('  minutes: 20', '').replace('  servings:', '  prep: overnight\n  servings:'))
            with self.assertRaisesRegex(ValueError, 'app_catalog.minutes'):
                approved_recipes(path.parent)

    def test_export_only_editor_approved_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "2020-01-01-pepper.md").write_text(POST.replace("approved: true", "approved: false"), encoding="utf-8")
            (root / "2020-01-02-other.md").write_text(POST, encoding="utf-8")
            recipes = approved_recipes(root)
            self.assertEqual(len(recipes), 1)
            self.assertEqual(recipes[0]["ingredients"], ["Sample ingredient"])
            self.assertNotIn("approved", recipes[0])
            self.assertEqual(recipes[0]["steps"], ["Sample step"])

    def test_optional_cookbook_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "2020-01-01-pepper.md"
            post = POST.replace("  id: sample", "  id: sample\n  photo: recipe_rice\n  summary: Quick lunch\n  stepIngredients: [[0]]")
            path.write_text(post, encoding="utf-8")
            recipe, = approved_recipes(root)
            self.assertEqual(recipe["stepIngredients"], [[0]])
            self.assertEqual(recipe["photo"], "recipe_rice")
            self.assertEqual(recipe["summary"], "Quick lunch")
            for bad in ["[]", "[[true]]", "[[0, 0]]", "[[1]]", "[[-1]]"]:
                with self.subTest(mapping=bad), self.assertRaisesRegex(ValueError, "stepIngredients"):
                    path.write_text(post.replace("[[0]]", bad), encoding="utf-8")
                    approved_recipes(root)
            path.write_text(post.replace("recipe_rice", "https://example.invalid/picture"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid photo"):
                approved_recipes(root)

    def test_reject_duplicate_id_and_pantry_as_meal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "2020-01-01-pepper.md").write_text(POST, encoding="utf-8")
            other = root / "2020-01-02-other.md"
            other.write_text(POST, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"other\.md: invalid id"):
                approved_recipes(root)
            other.write_text(POST.replace("role: main", "role: pantry"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"other\.md: invalid role or meals"):
                approved_recipes(root)


if __name__ == "__main__":
    unittest.main()
