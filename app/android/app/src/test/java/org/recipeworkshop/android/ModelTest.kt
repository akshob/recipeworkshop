package org.recipeworkshop.android

import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.JsonObject
import org.junit.Assert.*
import org.junit.Test

internal fun fixtureRecipe(id: String = "fixture") = Recipe(
    id = id, title = "Synthetic fixture", role = "main", meals = listOf("lunch", "dinner"),
    minutes = 25, servings = "2 servings", ingredients = listOf("Fixture ingredient"),
    steps = listOf("Fixture step one.", "Fixture step two."), diets = listOf("vegan", "dairy-free"),
)

internal fun fixtureCatalog(recipes: List<Recipe> = listOf(fixtureRecipe()), revision: Int = 1): String =
    """{"version":1,"revision":$revision,"recipes":${localJson.encodeToString(recipes)}}"""

internal fun fixtureDraft() = Draft(
    id = "123e4567-e89b-42d3-a456-426614174000",
    title = "Synthetic fixture", ingredients = "Fixture ingredients",
    steps = "Fixture instructions", permission = true,
)

class ModelTest {
    @Test fun neutralDishesUseFallbackOnlyAndNeverInferUnreviewedDietMatches() {
        val neutral = fixtureRecipe("neutral").copy(role = "dish", meals = emptyList(), diets = emptyList(), credit = "Site credit")
        val lunch = fixtureRecipe("lunch")
        val pantry = fixtureRecipe("pantry").copy(role = "pantry", meals = emptyList(), minutes = 15)
        val slow = fixtureRecipe("slow").copy(minutes = 60)
        val catalog = Catalog.read(fixtureCatalog(listOf(neutral, lunch, pantry, slow)))
        assertTrue(catalog.valid)
        assertEquals(neutral, catalog.recipes.first())
        assertEquals("Dish", neutral.role.label())
        assertTrue(Filters(diets = setOf("vegetarian")).matches(neutral))
        assertFalse(Filters(diets = setOf("vegan")).matches(neutral))
        assertFalse(Filters(diets = setOf("gluten-free")).matches(neutral))
        val breakfast = catalog.todayRecipes("breakfast", Filters(maxMinutes = 30, diets = setOf("vegetarian")))
        assertTrue(breakfast.meal.isEmpty())
        assertEquals(listOf(neutral, lunch), breakfast.otherDishes)
        assertEquals(listOf(pantry), breakfast.pantry)
        val vegan = catalog.todayRecipes("breakfast", Filters(maxMinutes = 30, diets = setOf("vegan")))
        assertEquals(listOf(lunch), vegan.otherDishes)
        assertEquals(listOf(pantry), vegan.pantry)
        val matches = catalog.todayRecipes("lunch", Filters(maxMinutes = 30))
        assertEquals(listOf(lunch), matches.meal)
        assertTrue(matches.otherDishes.isEmpty())
        assertTrue(matches.pantry.isEmpty())
        assertTrue(Catalog(listOf(neutral.copy(meals = listOf("lunch")))).todayRecipes("lunch", Filters()).meal.isEmpty())
        assertEquals(neutral.credit, AppState.decode(AppState().open(neutral).encoded()).recipe?.credit)
        assertFalse(Catalog.read(fixtureCatalog(listOf(neutral)).replace("\"Site credit\"", "7")).valid)
    }

    @Test fun optionalEditorialMetadataIsStrictAndBackwardsCompatible() {
        val recipe = fixtureRecipe().copy(
            photo = "recipe_fixture", summary = "Synthetic editorial summary.",
            stepIngredients = listOf(listOf(0), emptyList()),
        )
        assertEquals(recipe, Catalog.read(fixtureCatalog(listOf(recipe))).recipes.single())
        val old = fixtureCatalog().replace(",\"photo\":null,\"stepIngredients\":null,\"summary\":null", "")
        assertTrue(Catalog.read(old).valid)
        assertNull(Catalog.read(old).recipes.single().stepIngredients)
        assertTrue(Catalog.read(fixtureCatalog(listOf(recipe.copy(photo = "recipe_" + "a".repeat(64))))).valid)
        val invalid = listOf(
            recipe.copy(stepIngredients = listOf(listOf(0))),
            recipe.copy(stepIngredients = listOf(listOf(-1), emptyList())),
            recipe.copy(stepIngredients = listOf(listOf(1), emptyList())),
            recipe.copy(stepIngredients = listOf(listOf(0, 0), emptyList())),
        ).map { fixtureCatalog(listOf(it)) } + listOf(
            "https://example.com/image.jpg", "../recipe_image", "recipe_", "recipe_image\n",
            "recipe_" + "a".repeat(65), "recipe_Image", "recipe_image.png",
        ).map { fixtureCatalog(listOf(recipe.copy(photo = it))) } + listOf(
            fixtureCatalog(listOf(recipe)).replace("[[0],[]]", "[[\"0\"],[]]"),
            fixtureCatalog(listOf(recipe)).replace("[[0],[]]", "[[0.5],[]]"),
            fixtureCatalog(listOf(recipe)).replace("\"Synthetic editorial summary.\"", "42"),
        )
        invalid.forEach { raw -> assertFalse(raw, Catalog.read(raw).valid) }
    }

    @Test fun tabsAndInstantMealKeepIndependentChoicesThroughPersistence() {
        val initial = AppState(
            filters = Filters(maxMinutes = 30), mealSelection = "lunch",
            filterDraft = Filters(diets = setOf("vegan")), mealPickerOpen = true,
        )
        val explore = initial.copy(tab = Tab.BROWSE).withFilters(Filters(meal = "dinner")).withQuery("lemon")
        val saved = explore.copy(tab = Tab.SAVED).withFilters(Filters(diets = setOf("vegan"))).withQuery("rice")
        val restored = AppState.decode(saved.copy(
            appearance = Appearance.DARK, largerInstructions = true, reviewingDraft = true,
        ).encoded())
        assertEquals(Filters(maxMinutes = 30), restored.filters)
        assertEquals("lunch", restored.currentMeal(8))
        assertEquals("lemon", restored.browseSearch)
        assertEquals("rice", restored.savedSearch)
        assertEquals(Filters(meal = "dinner"), restored.browseFilters)
        assertEquals(Filters(diets = setOf("vegan")), restored.savedFilters)
        assertFalse(restored.back().mealPickerOpen)
        assertNotNull(restored.back().filterDraft)
        assertNull(restored.back().back().filterDraft)
        assertTrue(restored.largerInstructions)
        assertEquals(Appearance.DARK, restored.appearance)
    }

    @Test fun legacyStateMigratesSharedChoicesWithoutLosingDraftOrCooking() {
        val legacy = AppState().open(fixtureRecipe()).copy(
            filters = Filters(meal = "lunch", diets = setOf("vegan")), search = "fixture",
            cookStep = 1, checked = setOf(0), draft = fixtureDraft(),
        )
        val keys = setOf("browseFilters", "savedFilters", "browseSearch", "savedSearch", "mealSelection")
        val raw = JsonObject(localJson.parseToJsonElement(legacy.encoded()).jsonObject.filterKeys { it !in keys }).toString()
        val restored = AppState.decode(raw)
        assertEquals(legacy.filters, restored.browseFilters)
        assertEquals("fixture", restored.savedSearch)
        assertEquals("lunch", restored.currentMeal(8))
        assertEquals(legacy.draft, restored.draft)
        assertEquals(1, restored.cookStep)
        assertEquals(setOf(0), restored.checked)
        assertEquals(restored, AppState.decode(restored.encoded()))
        assertEquals(restored.filters, restored.copy(tab = Tab.BROWSE).withFilters(Filters()).filters)
    }

    @Test fun reviewBackReturnsToEditorAndRetainsDraft() {
        val state = AppState(screen = Screen.SUBMISSION, reviewingDraft = true, draft = fixtureDraft())
        assertEquals(Screen.SUBMISSION, state.back().screen)
        assertFalse(state.back().reviewingDraft)
        assertEquals(state.draft, state.back().draft)
        assertEquals(Screen.HOME, state.back().back().screen)
    }

    @Test fun catalogSupportsEmptyAndTextOrNumericYield() {
        assertTrue(Catalog.read(fixtureCatalog(emptyList())).valid)
        assertTrue(Catalog.read(fixtureCatalog(emptyList())).recipes.isEmpty())
        assertEquals("2 servings", Catalog.read(fixtureCatalog()).recipes.single().servings)
        assertEquals("2", Catalog.read(fixtureCatalog().replace("\"2 servings\"", "2")).recipes.single().servings)
    }

    @Test fun catalogRejectsWholeSnapshotOnDuplicatesOrInvalidEntries() {
        val raw = fixtureCatalog()
        val invalid = listOf(
            fixtureCatalog(listOf(fixtureRecipe(), fixtureRecipe())),
            fixtureCatalog(listOf(fixtureRecipe(), fixtureRecipe("bad").copy(title = ""))),
            fixtureCatalog(listOf(fixtureRecipe().copy(diets = listOf("dairy_free")))),
            raw.replace("\"version\":1", "\"version\":2"),
            raw.replace("\"version\":1", "\"version\":\"1\""),
            raw.replace("\"minutes\":25", "\"minutes\":-1"),
            raw.replace("\"minutes\":25", "\"minutes\":\"25\""),
            raw.replace("\"meals\":[\"lunch\",\"dinner\"]", "\"meals\":[1]"),
            raw.replace("\"2 servings\"", "true"),
            raw.replace("\"role\":\"main\",", ""),
            """{"version":1,"revision":2,"recipes":{}}""",
            "not JSON",
        )
        invalid.forEach { value ->
            val catalog = Catalog.read(value)
            assertFalse(value, catalog.valid)
            assertTrue(value, catalog.recipes.isEmpty())
        }
    }

    @Test fun sparseRecipesDoNotGainInventedIngredientsOrSteps() {
        val sparse = fixtureRecipe().copy(ingredients = emptyList(), steps = emptyList(), meals = emptyList(), minutes = 0, servings = "")
        val decoded = Catalog.read(fixtureCatalog(listOf(sparse)))
        assertTrue(decoded.valid)
        assertEquals(sparse, decoded.recipes.single())
        assertFalse(Filters(maxMinutes = 30).matches(sparse))
    }

    @Test fun filtersIntersectAllSelectedPreferences() {
        val recipe = fixtureRecipe()
        assertTrue(Filters(meal = "lunch", role = "main", diets = setOf("vegan", "dairy-free"), maxMinutes = 30).matches(recipe))
        assertFalse(Filters(diets = setOf("vegan", "gluten-free")).matches(recipe))
        assertFalse(Filters(meal = "breakfast").matches(recipe))
        assertFalse(Filters(maxMinutes = 15).matches(recipe))
        assertFalse(Filters(role = "pantry").matches(recipe))
        assertEquals("breakfast", mealAt(8))
        assertEquals("lunch", mealAt(13))
        assertEquals("dinner", mealAt(19))
    }

    @Test fun navigationAndCookingPersistAcrossRecreation() {
        val recipe = fixtureRecipe()
        val state = AppState(tab = Tab.SAVED, favorites = setOf(recipe.id), filters = Filters(diets = setOf("vegan")))
            .open(recipe).copy(
                screen = Screen.COOK, cookingStarted = true, cookStep = 1, checked = setOf(0),
                filterDraft = Filters(maxMinutes = 15), scrolls = mapOf("recipe-fixture-all" to 420),
            )
        val restored = AppState.decode(state.encoded())
        assertEquals(state, restored)
        assertEquals(state.filters, restored.back().filters)
        assertNull(restored.back().filterDraft)
        assertEquals(Screen.RECIPE, restored.back().back().screen)
        assertEquals(Tab.SAVED, restored.back().back().back().tab)
        assertEquals(Screen.HOME, restored.back().back().back().screen)
        assertEquals(recipe, restored.recipe)
        assertEquals(setOf(0), restored.checked)
    }

    @Test fun browsingAnotherRecipePreservesSessionAndIngredientChecks() {
        val recipe = fixtureRecipe()
        val state = AppState(tab = Tab.BROWSE, favorites = setOf(recipe.id), draft = fixtureDraft())
            .open(recipe).requestCooking().copy(cookStep = 1, checked = setOf(0), showIngredients = true)
        assertEquals(1, state.open(recipe).cookStep)
        val otherRecipe = fixtureRecipe("other").copy(title = "Other recipe", ingredients = listOf("Other ingredient"))
        val other = state.back().open(otherRecipe)
        assertEquals(otherRecipe, other.recipe)
        assertEquals(recipe, other.activeCookingRecipe)
        assertEquals(1, other.cookStep)
        assertEquals(setOf(0), other.checked)
        assertTrue(other.cookingStarted)
        assertTrue(other.showIngredients)
        assertTrue(other.recipeChecks.isEmpty())
        assertNull(other.pendingCookingRecipe)
        val preview = other.toggleRecipeIngredient(0).toggleRecipeIngredient(0)
        assertTrue(preview.recipeChecks.isEmpty())
        assertEquals(setOf(0), preview.checked)
        val restored = AppState.decode(preview.encoded())
        assertEquals(preview, restored)
        val resumed = restored.resumeCooking()
        assertEquals(recipe, resumed.recipe)
        assertEquals(recipe, resumed.cookingRecipe)
        assertEquals(Screen.COOK, resumed.screen)
        assertEquals(1, resumed.cookStep)
        assertEquals(setOf(0), resumed.checked)
        assertTrue(resumed.showIngredients)
        assertEquals(state.favorites, resumed.favorites)
        assertEquals(state.draft, resumed.draft)
        assertTrue(state.nextStep().cookingFinished)
        assertEquals(Screen.RECIPE, state.nextStep().screen)
    }

    @Test fun differentSessionRequiresConfirmationAndCancellationIsNonDestructive() {
        val first = fixtureRecipe()
        val second = fixtureRecipe("other").copy(title = "Other recipe")
        val original = AppState().open(first).requestCooking().copy(cookStep = 1, checked = setOf(0))
        val browsing = original.back().open(second)
        assertEquals(browsing, browsing.confirmCookingReplacement()) // No request cannot replace.
        val pending = browsing.requestCooking()
        assertEquals(Screen.RECIPE, pending.screen)
        assertEquals(first, pending.activeCookingRecipe)
        assertEquals(second, pending.pendingCookingRecipe)
        assertEquals(1, pending.cookStep)
        assertEquals(setOf(0), pending.checked)
        val cancelled = pending.back()
        assertNull(cancelled.pendingCookingRecipe)
        assertEquals(browsing, cancelled)
        val restored = AppState.decode(pending.encoded())
        assertEquals(pending, restored)
        val replacement = restored.confirmCookingReplacement()
        assertEquals(Screen.COOK, replacement.screen)
        assertEquals(second, replacement.recipe)
        assertEquals(second, replacement.activeCookingRecipe)
        assertEquals(0, replacement.cookStep)
        assertTrue(replacement.checked.isEmpty())
        assertNull(replacement.pendingCookingRecipe)
        assertEquals(first, original.open(first.copy(steps = listOf("Changed in new catalog"))).recipe)
        val same = original.back().requestCooking()
        assertEquals(first, same.activeCookingRecipe)
        assertEquals(1, same.cookStep)
        assertEquals(setOf(0), same.checked)
        assertNull(same.pendingCookingRecipe)
    }

    @Test fun legacyActiveSessionSurvivesFirstBrowseAndRelaunch() {
        val first = fixtureRecipe()
        val legacy = AppState(
            recipe = first, screen = Screen.COOK, cookingStarted = true, cookStep = 1, checked = setOf(0),
        )
        val raw = JsonObject(localJson.parseToJsonElement(legacy.encoded()).jsonObject.filterKeys {
            it !in setOf("cookingRecipe", "recipeChecked", "pendingCookingRecipe")
        }).toString()
        val restored = AppState.decode(raw).back().open(fixtureRecipe("other"))
        val relaunched = AppState.decode(restored.encoded()).resumeCooking()
        assertEquals(first, relaunched.recipe)
        assertEquals(first, relaunched.activeCookingRecipe)
        assertEquals(1, relaunched.cookStep)
        assertEquals(setOf(0), relaunched.checked)
    }

    @Test fun completedSessionsDoNotResumeOrPromptAndCookAgainResetsProgress() {
        val first = fixtureRecipe()
        val finished = AppState().open(first).requestCooking().copy(cookStep = 1, checked = setOf(0)).nextStep()
        assertNull(finished.activeCookingRecipe)
        assertEquals(finished, finished.resumeCooking())
        val again = finished.requestCooking()
        assertEquals(0, again.cookStep)
        assertTrue(again.checked.isEmpty())
        assertFalse(again.cookingFinished)
        assertNull(again.pendingCookingRecipe)
        val second = fixtureRecipe("other")
        assertEquals(second, finished.open(second).requestCooking().activeCookingRecipe)
        assertNull(finished.open(second).requestCooking().pendingCookingRecipe)
        val noMethod = again.back().open(second.copy(steps = emptyList()))
        assertEquals(noMethod, noMethod.requestCooking())
        assertEquals(first, noMethod.activeCookingRecipe)
    }

    @Test fun utf8LimitsAndPublicationPermissionAreEnforced() {
        val draft = fixtureDraft()
        assertNull(draft.validationError())
        assertNotNull(draft.copy(permission = false).validationError())
        assertNull(draft.copy(title = "é".repeat(80)).validationError())
        assertNotNull(draft.copy(title = "é".repeat(81)).validationError())
        assertNull(draft.copy(ingredients = "é".repeat(2_000)).validationError())
        assertNotNull(draft.copy(ingredients = "é".repeat(2_001)).validationError())
        assertNull(draft.copy(steps = "é".repeat(3_000)).validationError())
        assertNotNull(draft.copy(steps = "é".repeat(3_001)).validationError())
        assertNull(draft.copy(contact = "é".repeat(127), credit = "é".repeat(80)).validationError())
        assertNotNull(draft.copy(contact = "é".repeat(128)).validationError())
        assertNotNull(draft.copy(credit = "é".repeat(81)).validationError())
        assertNotNull(draft.copy(id = draft.id.uppercase()).validationError())
        assertNull(draft.copy(contact = "", credit = "").validationError())
        assertFalse(AppState(draft = draft).telemetryOptIn)
        assertFalse(AppState(telemetryOptIn = true).draft.permission)
    }
}
