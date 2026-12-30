package org.recipeworkshop.android

import android.graphics.Rect
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.height
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.window.layout.FoldingFeature
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], qualifiers = "w400dp-h850dp")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class AdaptiveUiTest {
    @get:Rule val compose = createComposeRule()

    @Test fun exploreDefaultAllShowsEveryGeneratedReleaseDishAndPantryEntry() {
        val catalog = Catalog.read(File(checkNotNull(System.getProperty("recipeworkshop.releaseCatalog"))).readText())
        assertTrue(catalog.valid)
        assertTrue(catalog.recipes.isNotEmpty())
        val state = AppState(tab = Tab.BROWSE)
        compose.setContent {
            WorkshopTheme { HomeContent(state, catalog, null, {}, {}) }
        }
        for (recipe in catalog.recipes) {
            compose.onNodeWithText(recipe.title).performScrollTo().assertIsDisplayed()
        }
        compose.onNodeWithText("Pantry essentials").performScrollTo().assertIsDisplayed()
    }

    @Test fun todayFallbackIsHonestlyLabelledFilteredAndCreditsRemainVisibleInRecipe() {
        val dish = fixtureRecipe().copy(title = "Other lunch dish", credit = "Fixture author")
        val pantry = fixtureRecipe("pantry").copy(title = "Fixture pantry staple", role = "pantry", meals = emptyList(), minutes = 15)
        val neutral = fixtureRecipe("neutral").copy(title = "Unreviewed diet dish", role = "dish", meals = emptyList(), diets = emptyList())
        val slow = fixtureRecipe("slow").copy(title = "Too slow", minutes = 90)
        val catalog = Catalog(listOf(dish, pantry, neutral, slow))
        var state by mutableStateOf(AppState(mealSelection = "breakfast", filters = Filters(maxMinutes = 30, diets = setOf("vegan"))))
        compose.setContent {
            WorkshopTheme {
                if (state.screen == Screen.RECIPE) RecipeContent(state, null) { state = it(state) }
                else HomeContent(state, catalog, null, { state = it(state) }, {})
            }
        }
        compose.onNodeWithText("No recipes for breakfast.").assertIsDisplayed()
        compose.onNodeWithText("Other dishes · not breakfast").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Other lunch dish").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Unreviewed diet dish").assertDoesNotExist()
        compose.onNodeWithText("Too slow").assertDoesNotExist()
        compose.onNodeWithText("From the pantry · staples, not meal suggestions").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Fixture pantry staple").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Other lunch dish").performScrollTo().performClick()
        compose.onNodeWithText("Credit: Fixture author").assertIsDisplayed()
        compose.runOnIdle {
            assertEquals("breakfast", state.mealSelection)
            assertEquals(setOf("vegan"), state.filters.diets)
            assertEquals(dish, state.recipe)
        }
    }

    @Test fun todayAndSavedResumeOriginalSnapshotAfterBrowsingAndRelaunchWithoutCatalog() {
        val active = fixtureRecipe().copy(title = "Active recipe snapshot")
        val other = fixtureRecipe("other").copy(title = "Another recipe")
        var state by mutableStateOf(
            AppState().open(active).requestCooking().copy(cookStep = 1, checked = setOf(0))
                .back().open(other).back(),
        )
        compose.setContent {
            WorkshopTheme(cooking = state.screen == Screen.COOK) {
                if (state.screen == Screen.COOK) CookingContent(state, null) { state = it(state) }
                else HomeContent(state, Catalog(emptyList()), null, { state = it(state) }, {})
            }
        }
        compose.onNodeWithText("Resume cooking").assertIsDisplayed().performClick()
        compose.onNodeWithText("Active recipe snapshot").assertIsDisplayed()
        compose.onNodeWithText("STEP 2 OF 2").assertIsDisplayed()
        compose.runOnIdle {
            assertEquals(setOf(0), state.checked)
            state = AppState.decode(state.back().open(other).back().copy(
                tab = Tab.SAVED, savedSearch = "no matches", savedFilters = Filters(maxMinutes = 1),
            ).encoded())
        }
        compose.onNodeWithText("Resume cooking").assertIsDisplayed().performClick()
        compose.onNodeWithText("Active recipe snapshot").assertIsDisplayed()
        compose.onNodeWithText("STEP 2 OF 2").assertIsDisplayed()
        compose.runOnIdle {
            assertEquals(active, state.recipe)
            assertEquals(setOf(0), state.checked)
            assertEquals("no matches", state.savedSearch)
        }
    }

    @Test fun browsingChecksAndCancelledReplacementKeepActiveSessionUntilExplicitConfirmation() {
        val active = fixtureRecipe().copy(
            title = "Original cooking snapshot", ingredients = listOf("Active first", "Active second"),
        )
        val other = fixtureRecipe("other").copy(title = "Different recipe", ingredients = listOf("Other ingredient"))
        var state by mutableStateOf(
            AppState().open(active).requestCooking().copy(cookStep = 1, checked = setOf(1))
                .back().open(other),
        )
        compose.setContent {
            WorkshopTheme(cooking = state.screen == Screen.COOK) {
                if (state.screen == Screen.COOK) CookingContent(state, null) { state = it(state) }
                else RecipeContent(state, null) { state = it(state) }
            }
        }
        compose.onNodeWithText("Other ingredient").performScrollTo().performClick()
        compose.runOnIdle {
            assertEquals(setOf(1), state.checked)
            assertEquals(setOf(0), state.recipeChecks)
        }
        compose.onNodeWithText("Start cooking").performScrollTo().performClick()
        compose.onNodeWithText("Replace current cooking session?").assertIsDisplayed()
        compose.runOnIdle {
            assertEquals(active, state.activeCookingRecipe)
            assertEquals(1, state.cookStep)
            assertEquals(setOf(1), state.checked)
        }
        compose.onNodeWithText("Keep current session").performClick()
        compose.runOnIdle {
            assertNull(state.pendingCookingRecipe)
            assertEquals(active, state.activeCookingRecipe)
            assertEquals(other, state.recipe)
            assertEquals(setOf(1), state.checked)
        }
        compose.onNodeWithText("Start cooking").performScrollTo().performClick()
        compose.runOnIdle { state = AppState.decode(state.encoded()) }
        compose.onNodeWithText("Replace and start").performClick()
        compose.onNodeWithText("Different recipe").assertIsDisplayed()
        compose.onNodeWithText("STEP 1 OF 2").assertIsDisplayed()
        compose.runOnIdle {
            assertEquals(other, state.activeCookingRecipe)
            assertEquals(0, state.cookStep)
            assertEquals(setOf(0), state.checked)
            assertNull(state.pendingCookingRecipe)
        }
    }

    @Test fun mealPickerCommitsImmediatelyWithoutChangingTimeOrOtherTabs() {
        var state by mutableStateOf(AppState(
            mealSelection = "lunch", mealPickerOpen = true, filters = Filters(maxMinutes = 30),
            browseFilters = Filters(diets = setOf("vegan")),
        ))
        compose.setContent {
            WorkshopTheme {
                if (state.mealPickerOpen) MealPicker(state) { state = it(state) }
                else HomeContent(state, Catalog.read(fixtureCatalog()), null, { state = it(state) }, {})
            }
        }
        compose.onNodeWithText("Breakfast").performClick()
        compose.runOnIdle {
            assertEquals("breakfast", state.mealSelection)
            assertFalse(state.mealPickerOpen)
            assertNull(state.filterDraft)
            assertEquals(Filters(maxMinutes = 30), state.filters)
            assertEquals(Filters(diets = setOf("vegan")), state.browseFilters)
        }
        compose.onNodeWithText("No recipes for breakfast.").assertIsDisplayed()
    }

    @Test fun missingLocalPhotoKeepsEditorialSummaryAndRealTimeAndYield() {
        val recipe = fixtureRecipe().copy(
            photo = "recipe_not_bundled", summary = "An editorial fixture, without an invented image.",
        )
        compose.setContent {
            WorkshopTheme {
                RecipeContent(AppState().open(recipe), null) {}
            }
        }
        compose.onNodeWithText("Synthetic fixture").assertIsDisplayed()
        compose.onNodeWithText("25 min · 2 servings").assertIsDisplayed()
        compose.onNodeWithText("An editorial fixture, without an invented image.").assertIsDisplayed()
        compose.onNodeWithText("Start cooking").assertIsDisplayed()
    }

    @Test fun betaEmptyOffersWorkingDraftEditorAndReviewWithoutService() {
        var state by mutableStateOf(AppState())
        compose.setContent {
            WorkshopTheme {
                if (state.screen == Screen.SUBMISSION) SubmissionContent(
                    state, false, false,
                    edit = { transform -> state = state.copy(draft = transform(state.draft)) },
                    send = { fail("No service must mean no send") }, newDraft = {}, fold = null,
                    change = { state = it(state) },
                ) else HomeContent(state, Catalog(emptyList()), null, { state = it(state) }, {})
            }
        }
        compose.onNodeWithText("Your cookbook starts here.").assertIsDisplayed()
        compose.onNodeWithText("Write a recipe").performScrollTo().performClick()
        compose.onNodeWithText("Recipe title").performTextReplacement("Private fixture")
        compose.onNodeWithText("Ingredients — one per line").performScrollTo().performTextReplacement("One ingredient\nAnother ingredient")
        compose.onNodeWithText("Method — one step per line").performScrollTo().performTextReplacement("First step\nLast step")
        compose.onNodeWithText("Review draft").performScrollTo().performClick()
        compose.onNodeWithText("Contact (optional)").performScrollTo().performTextReplacement("fixture@example.test")
        compose.onNodeWithText("Credit / name (optional)").performScrollTo().performTextReplacement("Fixture writer")
        compose.onNodeWithText("I have the right to share this recipe and give permission for Recipe Workshop to publish it.")
            .performScrollTo().performClick()
        compose.onNodeWithText("Send recipe").performScrollTo().assertIsNotEnabled()
        compose.runOnIdle {
            assertTrue(state.reviewingDraft)
            assertEquals("Private fixture", state.draft.title)
            assertEquals("fixture@example.test", state.draft.contact)
            assertTrue(state.draft.permission)
            assertFalse(state.telemetryOptIn)
            state = AppState.decode(state.encoded())
        }
        compose.onNodeWithText("Edit recipe").performScrollTo().performClick()
        compose.onNodeWithText("Private fixture").performScrollTo().assertIsDisplayed()
    }

    @Test fun incompleteReviewExplainsMissingContentAndCanReturnToEditor() {
        var state by mutableStateOf(AppState(screen = Screen.SUBMISSION, reviewingDraft = true))
        compose.setContent {
            WorkshopTheme {
                SubmissionContent(state, false, false, {}, {}, {}, null) { state = it(state) }
            }
        }
        compose.onNodeWithText("Add a recipe title.").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Edit recipe").performScrollTo().performClick()
        compose.onNodeWithText("Recipe title").assertIsDisplayed()
    }

    @Test fun savedSearchDoesNotEditExploreOrTodayAndSearchIncludesIngredients() {
        var state by mutableStateOf(AppState(
            tab = Tab.SAVED, favorites = setOf("fixture"), browseSearch = "unrelated",
            filters = Filters(maxMinutes = 15),
        ))
        compose.setContent {
            WorkshopTheme { HomeContent(state, Catalog.read(fixtureCatalog()), null, { state = it(state) }, {}) }
        }
        compose.onNodeWithText("Search recipes or ingredients").performTextReplacement("ingredient")
        compose.onNodeWithText("Synthetic fixture").performScrollTo().assertIsDisplayed()
        compose.runOnIdle {
            assertEquals("unrelated", state.browseSearch)
            assertEquals(Filters(maxMinutes = 15), state.filters)
            state = state.copy(tab = Tab.BROWSE)
        }
        compose.onNodeWithText("No matching recipes.").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Clear search and filters").performScrollTo().performClick()
        compose.runOnIdle { assertEquals("ingredient", state.savedSearch) }
    }

    @Test fun mappedCookingUsesOriginalIndicesAndEmptyStepDoesNotInventIngredients() {
        val recipe = fixtureRecipe().copy(
            ingredients = listOf("First ingredient", "Second ingredient"),
            stepIngredients = listOf(listOf(1), emptyList()),
        )
        var state by mutableStateOf(AppState().open(recipe).requestCooking())
        compose.setContent {
            WorkshopTheme(cooking = true) { CookingContent(state, null) { state = it(state) } }
        }
        compose.onNodeWithText("For this step").assertIsDisplayed()
        compose.onNodeWithText("First ingredient").assertDoesNotExist()
        compose.onNodeWithText("Second ingredient").performClick()
        compose.runOnIdle { assertEquals(setOf(1), state.checked) }
        compose.onNodeWithText("Show ingredients (1/2)").performClick()
        compose.onNodeWithText("First ingredient").assertIsDisplayed()
        compose.onNodeWithText("Second ingredient")
            .assert(SemanticsMatcher.expectValue(SemanticsProperties.StateDescription, "For this step"))
        compose.onNodeWithText("Return to current step").performClick()
        compose.onNodeWithText("Next step").performClick()
        compose.onNodeWithText("No ingredients linked to this step.").assertIsDisplayed()
        compose.runOnIdle { assertEquals(setOf(1), state.checked) }
    }

    @Test fun themeHonorsDarkPreferenceAndAlwaysDarkCooking() {
        var appearance by mutableStateOf(Appearance.LIGHT)
        var cooking by mutableStateOf(false)
        var background = androidx.compose.ui.graphics.Color.Unspecified
        var primary = androidx.compose.ui.graphics.Color.Unspecified
        compose.setContent {
            WorkshopTheme(appearance, cooking) {
                background = MaterialTheme.colorScheme.background
                primary = MaterialTheme.colorScheme.primary
                Text("Theme")
            }
        }
        compose.runOnIdle {
            assertEquals(androidx.compose.ui.graphics.Color(0xfffaf9f6), background)
            assertEquals(androidx.compose.ui.graphics.Color(0xffb93819), primary)
            appearance = Appearance.DARK
        }
        compose.runOnIdle {
            assertEquals(androidx.compose.ui.graphics.Color(0xff121311), background)
            assertEquals(androidx.compose.ui.graphics.Color(0xffff795b), primary)
            appearance = Appearance.LIGHT
            cooking = true
        }
        compose.runOnIdle {
            assertEquals(androidx.compose.ui.graphics.Color(0xff121311), background)
            assertEquals(androidx.compose.ui.graphics.Color(0xfff5c65d), primary)
        }
    }

    @Test
    @Config(qualifiers = "w1000dp-h1000dp")
    fun resizingIntoTabletopAndBackRetainsSnapshotStepAndChecks() {
        val recipe = fixtureRecipe().copy(ingredients = listOf("Fixture ingredient", "Second ingredient"))
        var state by mutableStateOf(AppState().open(recipe).requestCooking())
        var tabletop by mutableStateOf(false)
        compose.setContent {
            val density = LocalDensity.current
            val hinge = if (tabletop) object : FoldingFeature {
                override val bounds = Rect(0, with(density) { 480.dp.roundToPx() }, with(density) { 1000.dp.roundToPx() }, with(density) { 500.dp.roundToPx() })
                override val isSeparating = true
                override val occlusionType = FoldingFeature.OcclusionType.FULL
                override val orientation = FoldingFeature.Orientation.HORIZONTAL
                override val state = FoldingFeature.State.HALF_OPENED
            } else null
            WorkshopTheme(cooking = true) { CookingContent(state, hinge) { state = it(state) } }
        }
        compose.onNodeWithText("Fixture ingredient").performClick()
        compose.onNodeWithText("Next step").performClick()
        compose.runOnIdle { tabletop = true }
        compose.onNodeWithText("STEP 2 OF 2").assertIsDisplayed()
        compose.onNodeWithText("Finish cooking").assertIsDisplayed()
        compose.runOnIdle {
            state = AppState.decode(state.encoded())
            assertEquals(setOf(0), state.checked)
            assertEquals(recipe, state.recipe)
            tabletop = false
        }
        compose.onNodeWithText("STEP 2 OF 2").assertIsDisplayed()
        compose.onNodeWithText("1 of 2 checked").assertIsDisplayed()
    }

    @Test fun compactGuidedCookingKeepsChecklistAndStepProgress() {
        var state by mutableStateOf(AppState().open(fixtureRecipe()))
        compose.setContent {
            MaterialTheme {
                if (state.screen == Screen.COOK) CookingContent(state, null) { state = it(state) }
                else RecipeContent(state, null) { state = it(state) }
            }
        }
        compose.onNodeWithText("Start cooking").performClick()
        compose.onNodeWithText("Fixture step one.").assertIsDisplayed()
        compose.onNodeWithText("Show ingredients (0/1)").performClick()
        compose.onNodeWithText("Fixture ingredient").performClick()
        compose.runOnIdle { assertEquals(setOf(0), state.checked) }
        compose.onNodeWithText("Return to current step").performClick()
        compose.onNodeWithText("Next step").performClick()
        compose.onNodeWithText("STEP 2 OF 2").assertIsDisplayed()
        compose.onNodeWithText("Finish cooking").performClick()
        compose.runOnIdle { assertTrue(state.cookingFinished) }
        compose.onNodeWithText("Cooking finished. Enjoy your meal.").assertIsDisplayed()
    }

    @Test
    @Config(qualifiers = "w1000dp-h800dp")
    fun expandedRecipeAndCookingHaveTwoUsefulPanes() {
        var state by mutableStateOf(AppState().open(fixtureRecipe()))
        compose.setContent {
            MaterialTheme {
                if (state.screen == Screen.COOK) CookingContent(state, null) { state = it(state) }
                else RecipeContent(state, null) { state = it(state) }
            }
        }
        compose.onNodeWithText("Ingredients").assertIsDisplayed()
        compose.onNodeWithText("Method").assertIsDisplayed()
        compose.onNodeWithText("Start cooking").performClick()
        compose.onNodeWithText("Fixture ingredient").assertIsDisplayed()
        compose.onNodeWithText("STEP 1 OF 2").assertIsDisplayed()
        compose.onNodeWithText("Next step").assertIsDisplayed()
    }

    @Test fun filterCloseDiscardsAndApplyCommitsDraft() {
        var state by mutableStateOf(AppState(filterDraft = Filters(diets = setOf("gluten-free"))))
        compose.setContent {
            MaterialTheme { FilterFlow(state, Catalog.read(fixtureCatalog()), null) { state = it(state) } }
        }
        compose.onNodeWithText("Close").performClick()
        compose.runOnIdle {
            assertEquals(Filters(), state.filters)
            assertNull(state.filterDraft)
            state = state.copy(filterDraft = Filters(maxMinutes = 15))
        }
        compose.onNodeWithText("Apply filters").performScrollTo().performClick()
        compose.runOnIdle {
            assertEquals(Filters(maxMinutes = 15), state.filters)
            assertNull(state.filterDraft)
        }
    }

    @Test fun largeTypeAndShortWindowKeepCookingControlsScrollable() {
        val state = AppState().open(fixtureRecipe()).requestCooking()
        compose.setContent {
            val density = LocalDensity.current
            CompositionLocalProvider(LocalDensity provides Density(density.density, 2f)) {
                MaterialTheme {
                    Box(Modifier.height(320.dp)) { CookingContent(state, null) { } }
                }
            }
        }
        compose.onNodeWithText("Next step").performScrollTo().assertIsDisplayed()
    }

    @Test
    @Config(qualifiers = "w800dp-h900dp")
    fun tabletopPlacesInstructionAboveFoldAndControlsBelow() {
        compose.setContent {
            val density = LocalDensity.current
            val hinge = object : FoldingFeature {
                override val bounds = Rect(0, with(density) { 400.dp.roundToPx() }, with(density) { 800.dp.roundToPx() }, with(density) { 420.dp.roundToPx() })
                override val isSeparating = true
                override val occlusionType = FoldingFeature.OcclusionType.FULL
                override val orientation = FoldingFeature.Orientation.HORIZONTAL
                override val state = FoldingFeature.State.HALF_OPENED
            }
            MaterialTheme {
                TabletopOr(
                    hinge,
                    step = { Text("Upper instruction") },
                    controls = { Text("Lower controls") },
                    fallback = { Text("Fallback") },
                )
            }
        }
        compose.onNodeWithText("Upper instruction").assertIsDisplayed()
        compose.onNodeWithText("Lower controls").assertIsDisplayed()
        val upper = compose.onNodeWithText("Upper instruction").fetchSemanticsNode().boundsInRoot
        val lower = compose.onNodeWithText("Lower controls").fetchSemanticsNode().boundsInRoot
        assertTrue(upper.bottom < lower.top)
        compose.onNodeWithText("Fallback").assertDoesNotExist()
    }
}
