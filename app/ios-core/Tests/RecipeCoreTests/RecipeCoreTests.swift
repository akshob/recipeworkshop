import Foundation
import XCTest
@testable import RecipeCore

final class RecipeCoreTests: XCTestCase {
    func testMealBoundariesAndTimeZone() throws {
        let formatter = ISO8601DateFormatter()
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = try XCTUnwrap(TimeZone(secondsFromGMT: 0))
        for (hour, meal) in [("04:59", Meal.dinner), ("05:00", .breakfast), ("11:00", .lunch),
                             ("17:00", .dinner), ("00:00", .dinner)] {
            let instant = try XCTUnwrap(formatter.date(from: "2026-01-10T\(hour):00Z"))
            XCTAssertEqual(Meal.current(at: instant, calendar: calendar), meal)
        }
        calendar.timeZone = try XCTUnwrap(TimeZone(identifier: "Asia/Kolkata"))
        let instant = try XCTUnwrap(formatter.date(from: "2026-01-10T06:00:00Z"))
        XCTAssertEqual(Meal.current(at: instant, calendar: calendar), .lunch)
        XCTAssertEqual(Meal.nextBoundary(after: instant, calendar: calendar),
                       formatter.date(from: "2026-01-10T11:30:00Z"))
        let overnight = try XCTUnwrap(formatter.date(from: "2026-01-10T18:35:00Z"))
        XCTAssertEqual(Meal.nextBoundary(after: overnight, calendar: calendar),
                       formatter.date(from: "2026-01-10T23:30:00Z"))
    }

    func testCatalogStrictFiltersAndValidation() throws {
        let data = Data("""
        {"version":1,"revision":1,"recipes":[{"id":"sample","title":"Sample","role":"main",
        "servings":"2 servings","meals":["lunch"],"minutes":30,"ingredients":["Example"],
        "steps":["Example"],"diets":["vegan","dairy-free"]}]}
        """.utf8)
        let catalog = try Catalog.load(data)
        XCTAssertEqual(catalog.matching(meal: .lunch, limit: 30, diets: [.vegan, .dairyFree]).map(\.id), ["sample"])
        XCTAssertTrue(catalog.matching(meal: .lunch, limit: 29, diets: [.vegan]).isEmpty)
        XCTAssertTrue(catalog.matching(meal: .lunch, limit: 30, diets: [.vegan, .glutenFree]).isEmpty)
        XCTAssertThrowsError(try Catalog.load(Data(String(decoding: data, as: UTF8.self)
            .replacingOccurrences(of: "\"main\"", with: "\"pantry\"").utf8)))
    }

    func testCookbookMetadataStaysLocalAndReferencesOnlyExistingIngredients() throws {
        func load(_ indices: String, photo: String = "recipe_rice") throws -> Recipe {
            let data = Data("""
            {"version":1,"revision":2,"recipes":[{"id":"sample","title":"Sample","role":"main",
            "servings":"2 servings","meals":["lunch"],"minutes":25,"ingredients":["Rice","Lemon"],
            "steps":["Prepare rice","Finish"],"diets":[],"summary":"A quick lunch",
            "photo":"\(photo)","stepIngredients":\(indices)}]}
            """.utf8)
            let catalog = try Catalog.load(data)
            return try XCTUnwrap(catalog.recipes.first)
        }
        let recipe = try load("[[0],[1,0]]")
        XCTAssertEqual(recipe.stepIngredients?[1].map { recipe.ingredients[$0] }, ["Lemon", "Rice"])
        XCTAssertEqual(recipe.summary, "A quick lunch")
        for invalid in ["[[0]]", "[[0],[2]]", "[[],[-1]]", "[[1,1],[]]"] {
            XCTAssertThrowsError(try load(invalid))
        }
        XCTAssertThrowsError(try load("[[0],[1]]", photo: "https://example.invalid/picture"))
    }

    func testNeutralDishHasNoInferredMealOrDietAndOptionalCreditRoundTrips() throws {
        let data = Data("""
        {"version":1,"revision":2,"recipes":[{"id":"neutral","title":"Test neutral dish","role":"dish",
        "servings":"Test only","meals":[],"minutes":20,"ingredients":["Test only"],
        "steps":["Test only"],"diets":[],"credit":"Test contributor"}]}
        """.utf8)
        let catalog = try Catalog.load(data)
        XCTAssertEqual(catalog.recipes.first?.credit, "Test contributor")
        XCTAssertEqual(try Catalog.load(JSONEncoder().encode(catalog)), catalog)
        XCTAssertTrue(catalog.matching(meal: .lunch, limit: nil, diets: []).isEmpty)
        for mutation in [
            String(decoding: data, as: UTF8.self).replacingOccurrences(of: #""meals":[]"#, with: #""meals":["lunch"]"#),
            String(decoding: data, as: UTF8.self).replacingOccurrences(of: #""diets":[]"#, with: #""diets":["vegan"]"#),
            String(decoding: data, as: UTF8.self).replacingOccurrences(of: "Test contributor", with: "   ")
        ] {
            XCTAssertThrowsError(try Catalog.load(Data(mutation.utf8)))
        }
    }

    func testSubmissionRequiresExplicitPermissionAndRejectsRemoteTransport() async throws {
        var draft = ContributionDraft()
        draft.title = "Sample"
        draft.ingredients = "Example"
        draft.steps = "Example"
        XCTAssertFalse(draft.isValid)
        draft.permission = true
        XCTAssertTrue(draft.isValid)
        for value in ["https://example.com", "http://127.0.0.1:18787/unexpected",
                      "http://127.0.0.1:18787?token=not-a-real-token"] {
            let endpoint = try XCTUnwrap(URL(string: value))
            do {
                _ = try await LocalService(endpoint: endpoint).submit(draft)
                XCTFail("A local build only sends to a configured plain loopback origin.")
            } catch LocalService.ServiceError.notConfigured {
                continue
            }
        }
    }
}
