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
    def test_export_only_editor_approved_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "01.md").write_text(POST.replace("approved: true", "approved: false"), encoding="utf-8")
            (root / "02.md").write_text(POST, encoding="utf-8")
            recipes = approved_recipes(root)
            self.assertEqual(len(recipes), 1)
            self.assertEqual(recipes[0]["ingredients"], ["Sample ingredient"])
            self.assertNotIn("approved", recipes[0])
            self.assertEqual(recipes[0]["steps"], ["Sample step"])

    def test_optional_cookbook_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "01.md"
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
            (root / "01.md").write_text(POST, encoding="utf-8")
            other = root / "02.md"
            other.write_text(POST, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"02\.md: invalid id"):
                approved_recipes(root)
            other.write_text(POST.replace("role: main", "role: pantry"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, r"02\.md: invalid role or meals"):
                approved_recipes(root)


if __name__ == "__main__":
    unittest.main()
