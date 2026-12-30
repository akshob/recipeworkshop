import Foundation
import XCTest
import RecipeCore
#if canImport(RecipeWorkshopPolicy)
@testable import RecipeWorkshopPolicy
#else
@testable import RecipeWorkshop
#endif

final class WorkshopPolicyTests: XCTestCase {
    func testAutoUsesCurrentMealButBrowseKeepsPantryAndAllMeals() throws {
        let catalog = try syntheticCatalog()
        let filters = RecipeFilters()
        let noon = try XCTUnwrap(Calendar.current.date(from: DateComponents(year: 2026, month: 12, day: 9, hour: 12)))
        XCTAssertEqual(filters.today(in: catalog, at: noon).map(\.id), ["demo-lunch"])
        XCTAssertEqual(filters.browse(in: catalog).count, 3)

        var manual = filters
        manual.manualMeal = .dinner
        XCTAssertEqual(manual.today(in: catalog, at: noon).map(\.id), ["demo-dinner"])
        XCTAssertEqual(manual.browse(in: catalog).map(\.id), ["demo-dinner"])
    }

    func testTimeAndDietFiltersRequireEverySelectedDiet() throws {
        let catalog = try syntheticCatalog()
        var filters = RecipeFilters()
        filters.maximumMinutes = 20
        filters.diets = [.vegan, .dairyFree]
        XCTAssertEqual(filters.browse(in: catalog).map(\.id), ["demo-pantry"])
        filters.maximumMinutes = 40
        XCTAssertEqual(filters.browse(in: catalog).map(\.id), ["demo-dinner", "demo-pantry"])
    }

    func testOtherDishesAndPantryAreHonestFallbackAndKeepTimeAndDietConstraints() throws {
        let catalog = try syntheticCatalog()
        var filters = RecipeFilters(manualMeal: .breakfast)
        XCTAssertTrue(filters.today(in: catalog, at: Date()).isEmpty)
        XCTAssertEqual(filters.otherDishesAndPantry(in: catalog, at: Date()).count, 3)
        filters.maximumMinutes = 20
        filters.diets = [.vegan, .dairyFree]
        XCTAssertEqual(filters.otherDishesAndPantry(in: catalog, at: Date()).map(\.id), ["demo-pantry"])
        filters.maximumMinutes = 5
        XCTAssertTrue(filters.otherDishesAndPantry(in: catalog, at: Date()).isEmpty)
        filters = RecipeFilters(manualMeal: .lunch)
        XCTAssertFalse(filters.today(in: catalog, at: Date()).isEmpty)
        XCTAssertTrue(filters.otherDishesAndPantry(in: catalog, at: Date()).isEmpty, "Do not call other recipes meal matches")
    }

    func testNeutralDishAppearsInExploreAndFallbackButNeverAsDietOrMealMatch() throws {
        let catalog = try Catalog.load(Data("""
        {"version":1,"revision":2,"recipes":[{"id":"neutral","title":"Test neutral dish","role":"dish",
        "servings":"Test only","meals":[],"minutes":20,"ingredients":["Test only"],"steps":["Test only"],"diets":[]}]}
        """.utf8))
        var filters = RecipeFilters(manualMeal: .breakfast)
        XCTAssertTrue(filters.today(in: catalog, at: Date()).isEmpty)
        XCTAssertEqual(filters.otherDishesAndPantry(in: catalog, at: Date()).map(\.id), ["neutral"])
        XCTAssertEqual(RecipeFilters().browse(in: catalog).map(\.id), ["neutral"])
        filters.diets = [.vegan]
        XCTAssertTrue(filters.otherDishesAndPantry(in: catalog, at: Date()).isEmpty, "Vegetarian is not a reviewed vegan label")
    }

    func testShelfPreviewAndAppliedMatchesShareQueryAndSavedMembership() throws {
        let catalog = try syntheticCatalog()
        let date = Date()
        var state = WorkshopState()
        state.explore = ShelfPreferences(search: "SYNTHETIC DINNER")
        state.savedShelf = ShelfPreferences(search: "Synthetic ingredient")
        state.favorites = ["demo-lunch": "Synthetic lunch", "unavailable": "Unavailable save"]
        XCTAssertEqual(state.matchingRecipes(in: catalog, for: .browse, at: date).map(\.id), ["demo-dinner"])
        XCTAssertEqual(state.matchingRecipes(in: catalog, for: .saved, at: date).map(\.id), ["demo-lunch"])

        let draft = FilterDraft(tab: .browse, filters: RecipeFilters(maximumMinutes: 15))
        XCTAssertTrue(state.matchingRecipes(in: catalog, for: draft.tab, at: date, filters: draft.filters).isEmpty)
        XCTAssertEqual(state.explore?.filters, RecipeFilters(), "Preview must not mutate applied filters")
        state.apply(draft)
        XCTAssertTrue(state.matchingRecipes(in: catalog, for: .browse, at: date).isEmpty)
        XCTAssertEqual(state.matchingRecipes(in: catalog, for: .saved, at: date).map(\.id), ["demo-lunch"])

        state.savedShelf?.search = "pantry"
        XCTAssertTrue(state.matchingRecipes(in: catalog, for: .saved, at: date).isEmpty, "A query cannot include an unsaved match")
        state.favorites["demo-pantry"] = "Synthetic pantry"
        XCTAssertEqual(state.matchingRecipes(in: catalog, for: .saved, at: date).map(\.id), ["demo-pantry"])
        let noMatches = RecipeFilters(diets: [.glutenFree])
        XCTAssertTrue(state.matchingRecipes(in: catalog, for: .saved, at: date, filters: noMatches).isEmpty)
    }

    func testShelfSearchDoesNotNarrowTodayAndEmptySearchKeepsAllMatches() throws {
        let catalog = try syntheticCatalog()
        let date = Date()
        var state = WorkshopState()
        state.filters.manualMeal = .lunch
        state.explore = ShelfPreferences(search: "no matching query")
        state.savedShelf = ShelfPreferences(search: "another missing query")
        XCTAssertTrue(state.matchingRecipes(in: catalog, for: .browse, at: date).isEmpty)
        XCTAssertEqual(state.matchingRecipes(in: catalog, for: .today, at: date).map(\.id), ["demo-lunch"])
        state.explore?.search = ""
        XCTAssertEqual(state.matchingRecipes(in: catalog, for: .browse, at: date).count, 3)
        state.savedShelf?.search = ""
        XCTAssertTrue(state.matchingRecipes(in: catalog, for: .saved, at: date).isEmpty, "An empty query is still saves-only")
    }

    func testCookingClampsStepsAndRejectsOutOfRangeIngredients() throws {
        let recipe = try XCTUnwrap(syntheticCatalog().recipes.first)
        var cooking = CookingProgress(recipe: recipe)
        cooking.move(by: -100)
        XCTAssertEqual(cooking.safeStep, 0)
        cooking.move(by: 100)
        XCTAssertEqual(cooking.safeStep, recipe.steps.count - 1)
        cooking.toggleIngredient(-1)
        cooking.toggleIngredient(100)
        XCTAssertTrue(cooking.checkedIngredients.isEmpty)
        cooking.toggleIngredient(0)
        XCTAssertEqual(cooking.checkedIngredients, [0])
        cooking.toggleIngredient(0)
        XCTAssertTrue(cooking.checkedIngredients.isEmpty)
    }

    func testRecipePreparationPersistsIntoCookingAndResumeKeepsChecklist() throws {
        let recipe = try XCTUnwrap(syntheticCatalog().recipes.first)
        var state = WorkshopState()
        state.toggleIngredient(0, for: recipe)
        state.toggleIngredient(100, for: recipe)
        XCTAssertEqual(state.checkedIngredients(for: recipe), [0])
        var restored = try JSONDecoder().decode(WorkshopState.self, from: JSONEncoder().encode(state))
        XCTAssertTrue(restored.beginCooking(recipe))
        XCTAssertNil(restored.preparation)
        XCTAssertEqual(restored.cooking?.checkedIngredients, [0])
        restored.cooking?.move(by: 1)
        XCTAssertFalse(restored.beginCooking(recipe), "Resume must not reset a session")
        XCTAssertEqual(restored.cooking?.safeStep, 1)
        XCTAssertEqual(restored.cooking?.checkedIngredients, [0])
        restored.toggleIngredient(0, for: recipe)
        XCTAssertEqual(restored.cooking?.checkedIngredients, [])
        XCTAssertNil(restored.preparation, "Recipe-detail edits share the active cooking checklist")
    }

    func testPreparationCannotLeakIntoOtherRecipeOrChangedIngredientSnapshot() throws {
        let catalog = try syntheticCatalog()
        let recipe = try XCTUnwrap(catalog.recipes.first)
        var state = WorkshopState()
        state.toggleIngredient(0, for: recipe)
        var json = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(recipe)) as? [String: Any])
        json["ingredients"] = ["Changed synthetic ingredient"]
        let changed = try JSONDecoder().decode(Recipe.self, from: JSONSerialization.data(withJSONObject: json))
        XCTAssertTrue(state.checkedIngredients(for: changed).isEmpty)
        let other = try XCTUnwrap(catalog.recipes.last)
        XCTAssertTrue(state.beginCooking(other))
        XCTAssertEqual(state.cooking?.checkedIngredients, [])
    }

    func testStateRoundTripPreservesNavigationDraftFiltersAndCookingSnapshot() throws {
        let recipe = try XCTUnwrap(syntheticCatalog().recipes.first)
        var state = WorkshopState()
        state.filters.manualMeal = .dinner
        state.filters.maximumMinutes = 45
        state.filters.diets = [.glutenFree]
        state.explore = ShelfPreferences(filters: RecipeFilters(maximumMinutes: 30), search: "index query")
        state.savedShelf = ShelfPreferences(filters: RecipeFilters(diets: [.vegan]), search: "saved query")
        state.tab = .saved
        state.favorites[recipe.id] = recipe.title
        state.selectedRecipe = recipe
        state.cooking = CookingProgress(recipe: recipe)
        state.cooking?.move(by: 1)
        state.cooking?.toggleIngredient(0)
        state.contribution.title = "Synthetic draft only"
        let id = state.contribution.id
        let restored = try JSONDecoder().decode(WorkshopState.self, from: JSONEncoder().encode(state))
        XCTAssertEqual(restored.filters, state.filters)
        XCTAssertEqual(restored.explore, state.explore)
        XCTAssertEqual(restored.savedShelf, state.savedShelf)
        XCTAssertEqual(restored.tab, .saved)
        XCTAssertEqual(restored.favorites, state.favorites)
        XCTAssertEqual(restored.selectedRecipe, recipe)
        XCTAssertEqual(restored.cooking, state.cooking)
        XCTAssertEqual(restored.contribution.id, id)
        XCTAssertEqual(restored.contribution.title, "Synthetic draft only")
    }

    func testTimeDietDraftIsScopedAndClosingItsCopyCannotChangeAppliedChoices() {
        var state = WorkshopState()
        state.filters.manualMeal = .lunch
        let original = state.filters
        var draft = FilterDraft(tab: .today, filters: original)
        draft.filters.maximumMinutes = 15
        draft.filters.diets = [.vegan]
        XCTAssertEqual(state.filters, original, "Editing or dropping a value draft must not mutate applied state")
        // Even if navigation changes, Apply belongs to the originating shelf.
        state.tab = .saved
        // Instant meal changes are not reverted by a stale filter draft.
        state.filters.manualMeal = .dinner
        state.apply(draft)
        XCTAssertEqual(state.filters.manualMeal, .dinner)
        XCTAssertEqual(state.filters.maximumMinutes, 15)
        XCTAssertEqual(state.filters.activeFilterCount, 2)
        XCTAssertEqual(state.filters(for: .saved), RecipeFilters())
        XCTAssertEqual(state.filters(for: .browse), RecipeFilters())
    }

    func testIndependentShelfFiltersDoNotLeakAndOldStateStillDecodes() throws {
        var state = WorkshopState()
        state.filters.manualMeal = .breakfast
        state.setFilters(RecipeFilters(manualMeal: .dinner, maximumMinutes: 30, diets: [.vegan]), for: .browse)
        state.setFilters(RecipeFilters(maximumMinutes: 15), for: .saved)
        XCTAssertEqual(state.filters.manualMeal, .breakfast)
        XCTAssertEqual(state.filters(for: .browse).manualMeal, .dinner)
        XCTAssertEqual(state.filters(for: .saved).maximumMinutes, 15)
        XCTAssertTrue(state.filters(for: .saved).diets.isEmpty)
        var old = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(state)) as? [String: Any])
        old.removeValue(forKey: "explore")
        old.removeValue(forKey: "savedShelf")
        let restored = try JSONDecoder().decode(WorkshopState.self, from: JSONSerialization.data(withJSONObject: old))
        XCTAssertEqual(restored.filters.manualMeal, .breakfast)
        XCTAssertEqual(restored.filters(for: .browse), RecipeFilters())
        XCTAssertEqual(restored.filters(for: .saved), RecipeFilters())
        XCTAssertEqual(WorkshopTab.browse.rawValue, "browse")
        XCTAssertEqual(WorkshopTab.browse.title, "Explore")
    }

    func testCurrentIngredientsUseSuppliedIndicesIncludingAnExplicitEmptyStep() throws {
        let recipe = try XCTUnwrap(syntheticCatalog().recipes.first)
        var progress = CookingProgress(recipe: recipe)
        XCTAssertEqual(progress.currentIngredientIndices, [0])
        progress.move(by: 1)
        XCTAssertEqual(progress.currentIngredientIndices, [])
        progress.toggleIngredient(0)
        let restored = try JSONDecoder().decode(CookingProgress.self, from: JSONEncoder().encode(progress))
        XCTAssertEqual(restored.currentIngredientIndices, [])
        XCTAssertEqual(restored.checkedIngredients, [0])
        let noMetadata = try XCTUnwrap(syntheticCatalog().recipes.last)
        XCTAssertNil(CookingProgress(recipe: noMetadata).currentIngredientIndices)
    }

    func testInvalidMappingInRestoredSnapshotUsesFullListFallback() throws {
        let recipe = try XCTUnwrap(syntheticCatalog().recipes.first)
        var object = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(recipe)) as? [String: Any])
        for invalid in [[[0]], [[0], [1]], [[-1], []], [[0, 0], []]] {
            object["stepIngredients"] = invalid
            // A persisted snapshot is decoded independently of Catalog.load.
            let snapshot = try JSONDecoder().decode(Recipe.self, from: JSONSerialization.data(withJSONObject: object))
            XCTAssertNil(CookingProgress(recipe: snapshot).currentIngredientIndices, "\(invalid)")
        }
    }

    func testPhotoLookupRequiresStrictLocalAssetNameEvenForRestoredSnapshots() throws {
        let recipe = try XCTUnwrap(syntheticCatalog().recipes.first)
        XCTAssertEqual(recipe.bundledPhotoName, "recipe_test_only")
        var object = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(recipe)) as? [String: Any])
        for invalid in ["https://example.invalid/photo", "../recipe_test", "recipe_", "recipe_Test", "recipe_test\n"] {
            object["photo"] = invalid
            let snapshot = try JSONDecoder().decode(Recipe.self, from: JSONSerialization.data(withJSONObject: object))
            XCTAssertNil(snapshot.bundledPhotoName, invalid)
        }
    }

    func testReviewRequiresBoundedRequiredTextButPermissionRemainsSeparate() {
        var state = WorkshopState()
        XCTAssertFalse(state.contributionReadyForReview)
        state.contribution.title = "UI test draft only"
        state.contribution.ingredients = "Test ingredient only"
        state.contribution.steps = "Test step only"
        let id = state.contribution.id
        XCTAssertTrue(state.contributionReadyForReview)
        XCTAssertFalse(state.contribution.isValid, "Review must not silently grant publication permission")
        state.contribution.permission = true
        XCTAssertTrue(state.contribution.isValid)
        state.contribution.title = String(repeating: "é", count: 81)
        XCTAssertFalse(state.contributionReadyForReview, "Limits count UTF-8 bytes")
        state.contribution.title = " \n "
        XCTAssertFalse(state.contributionReadyForReview)
        XCTAssertEqual(state.contribution.id, id)
    }

    func testDiagnosticsDefaultOffAndOptOutClearsPersistentQueue() throws {
        var queue = DiagnosticQueue()
        queue.record(.recipeOpened)
        XCTAssertTrue(queue.events.isEmpty)
        queue.setEnabled(true)
        queue.record(.recipeOpened)
        let generation = queue.generation
        queue.setEnabled(false)
        queue.record(.cookingFinished)
        XCTAssertTrue(queue.events.isEmpty)
        XCTAssertNotEqual(queue.generation, generation)
        let restored = try JSONDecoder().decode(DiagnosticQueue.self, from: JSONEncoder().encode(queue))
        XCTAssertFalse(restored.isEnabled)
        XCTAssertTrue(restored.events.isEmpty)
    }

    func testDiagnosticQueueIsBoundedBatchesAt25AndAcknowledgesOnlySentPrefix() {
        var queue = DiagnosticQueue()
        queue.setEnabled(true)
        for _ in 0..<120 { queue.record(.recipeOpened) }
        XCTAssertEqual(queue.events.count, 100)
        let batch = queue.batch
        XCTAssertEqual(batch.count, 25)
        let generation = queue.generation
        queue.acknowledge(count: batch.count, generation: generation)
        XCTAssertEqual(queue.events.count, 75)
        queue.record(.contributionSent)
        XCTAssertEqual(queue.events.last?.name, "submission")
        XCTAssertEqual(queue.events.last?.value, "success")
    }

    func testClearOrOverflowDuringSendCannotAcknowledgeNewEvents() {
        var queue = DiagnosticQueue()
        queue.setEnabled(true)
        queue.record(.recipeOpened)
        let clearedGeneration = queue.generation
        queue.clear()
        queue.record(.cookingStarted)
        queue.acknowledge(count: 1, generation: clearedGeneration)
        XCTAssertEqual(queue.events.count, 1)
        XCTAssertEqual(queue.events.first?.name, "cooking_start")

        for _ in 0..<99 { queue.record(.recipeOpened) }
        let fullGeneration = queue.generation
        queue.record(.cookingFinished)
        queue.acknowledge(count: 25, generation: fullGeneration)
        XCTAssertEqual(queue.events.count, 100)
        XCTAssertEqual(queue.events.last?.name, "cooking_finish")
    }

    func testRestoringDropsNonAllowlistedDiagnostics() throws {
        var queue = DiagnosticQueue()
        queue.setEnabled(true)
        queue.record(.recipeOpened)
        let data = try JSONEncoder().encode(queue)
        var json = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: Any])
        json["events"] = [
            ["name": "recipe_open", "value": "success", "platform": "ios"],
            ["name": "recipe_open", "value": "secret recipe title", "platform": "ios"],
            ["name": "contact", "value": "person@example.invalid", "platform": "ios"],
            ["name": "submission", "value": "success", "platform": "android"]
        ]
        var restored = try JSONDecoder().decode(
            DiagnosticQueue.self, from: JSONSerialization.data(withJSONObject: json)
        )
        restored.sanitizeAfterRestoring()
        XCTAssertEqual(restored.events.count, 1)
        XCTAssertEqual(restored.events.first?.name, "recipe_open")
        XCTAssertEqual(restored.events.first?.value, "success")
    }

    func testOnlyExplicitLoopbackHTTPPortCanBeConfigured() {
        XCTAssertEqual(LocalEndpoint.parse(" http://127.0.0.1:18787/ ")?.port, 18787)
        for invalid in [
            "", "http://127.0.0.1", "https://127.0.0.1:18787", "http://localhost:18787",
            "http://127.0.0.2:18787", "http://example.invalid:18787", "file:///catalog.json",
            "http://127.0.0.1:18787@remote.invalid:80", "http://user@127.0.0.1:18787",
            "http://127.0.0.1:18787/path", "http://127.0.0.1:18787?token=x",
            "http://127.0.0.1:18787#fragment", "http://127.0.0.1:0", "http://127.0.0.1:65536"
        ] {
            XCTAssertNil(LocalEndpoint.parse(invalid), invalid)
        }
    }

    func testCatalogTransportRejectsRemoteAddressBeforeNetworking() async {
        do {
            _ = try await LocalCatalogTransport(endpoint: URL(string: "https://example.invalid")!).fetch()
            XCTFail("A remote catalog endpoint must be rejected")
        } catch CatalogTransportError.invalidEndpoint {
            // Expected: no URLSession task was created.
        } catch {
            XCTFail("Unexpected error: \(error)")
        }
    }

    private func syntheticCatalog() throws -> Catalog {
        try Catalog.load(Data(#"""
        {
          "version": 1, "revision": 1,
          "recipes": [
            {
              "id": "demo-lunch", "title": "Synthetic lunch", "role": "main",
              "servings": "Test only", "meals": ["lunch"], "minutes": 15,
              "ingredients": ["Synthetic ingredient"], "steps": ["Synthetic step one.", "Synthetic step two."],
              "stepIngredients": [[0], []], "photo": "recipe_test_only",
              "summary": "Synthetic editorial summary for policy tests only.",
              "diets": ["vegan"]
            },
            {
              "id": "demo-dinner", "title": "Synthetic dinner", "role": "main",
              "servings": "Test only", "meals": ["dinner"], "minutes": 30,
              "ingredients": ["Synthetic ingredient"], "steps": ["Synthetic method."],
              "diets": ["vegan", "dairy-free", "gluten-free"]
            },
            {
              "id": "demo-pantry", "title": "Synthetic pantry", "role": "pantry",
              "servings": "Test only", "meals": [], "minutes": 10,
              "ingredients": ["Synthetic ingredient"], "steps": ["Synthetic method."],
              "diets": ["vegan", "dairy-free"]
            }
          ]
        }
        """#.utf8))
    }
}
