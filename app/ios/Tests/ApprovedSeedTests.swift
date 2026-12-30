import Foundation
import XCTest
import RecipeCore

final class ApprovedSeedTests: XCTestCase {
    func testApprovedBundleContainsPublishedRecipesWithIngredientsMethodAndCredit() throws {
        // Native host resources first; portable SwiftPM checks read the same
        // generated repository seed without copying recipe content into tests.
#if canImport(UIKit)
        let url = try XCTUnwrap(Bundle.main.url(forResource: "catalog", withExtension: "json"))
#else
        let url = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("shared/catalog.json")
#endif
        let catalog = try Catalog.load(Data(contentsOf: url))
        XCTAssertEqual(catalog.version, 1)
        XCTAssertGreaterThanOrEqual(catalog.revision, 2)
        let required = Set(["pepper-rasam", "okra-sambar", "rasam-powder", "sambar-powder", "chutney-powder"])
        XCTAssertTrue(required.isSubset(of: Set(catalog.recipes.map(\.id))), "Future approved additions are welcome")
        for recipe in catalog.recipes {
            XCTAssertFalse(recipe.ingredients.isEmpty, recipe.id)
            XCTAssertFalse(recipe.steps.isEmpty, recipe.id)
            XCTAssertTrue((recipe.ingredients + recipe.steps).allSatisfy {
                !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            }, recipe.id)
        }
        let pepper = try XCTUnwrap(catalog.recipes.first { $0.id == "pepper-rasam" })
        XCTAssertEqual(pepper.credit, "Soumya Roopkumar")
        for id in ["pepper-rasam", "okra-sambar"] {
            let recipe = try XCTUnwrap(catalog.recipes.first { $0.id == id })
            XCTAssertEqual(recipe.role, "main")
            XCTAssertTrue(Set([Meal.lunch, .dinner]).isSubset(of: Set(recipe.meals)))
        }
        for id in ["rasam-powder", "sambar-powder", "chutney-powder"] {
            XCTAssertEqual(catalog.recipes.first { $0.id == id }?.role, "pantry")
        }
    }
}
