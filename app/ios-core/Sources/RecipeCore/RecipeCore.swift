import Foundation

public enum Meal: String, CaseIterable, Codable {
    case breakfast, lunch, dinner

    public static func current(at date: Date = Date(), calendar: Calendar = .current) -> Meal {
        switch calendar.component(.hour, from: date) {
        case 5..<11: return .breakfast
        case 11..<17: return .lunch
        default: return .dinner
        }
    }

    public static func nextBoundary(after date: Date, calendar: Calendar = .current) -> Date? {
        [5, 11, 17].compactMap {
            calendar.nextDate(
                after: date, matching: DateComponents(hour: $0, minute: 0, second: 0),
                matchingPolicy: .nextTime
            )
        }.min()
    }
}

public enum Diet: String, CaseIterable, Codable {
    case vegan
    case dairyFree = "dairy-free"
    case glutenFree = "gluten-free"
}

public struct Recipe: Codable, Identifiable, Equatable {
    public let id: String
    public let title: String
    public let role: String
    public let servings: String
    public let meals: [Meal]
    public let minutes: Int
    public let ingredients: [String]
    public let steps: [String]
    public let diets: [Diet]
    public let summary: String?
    public let credit: String?
    public let photo: String?
    public let stepIngredients: [[Int]]?

    fileprivate var hasValidDetails: Bool {
        if let summary, summary.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return false
        }
        if let credit, credit.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return false
        }
        if let photo, photo.range(of: #"\Arecipe_[a-z0-9_]{1,64}\z"#, options: .regularExpression) == nil {
            return false
        }
        guard let stepIngredients else { return true }
        return stepIngredients.count == steps.count && stepIngredients.allSatisfy { indices in
            Set(indices).count == indices.count && indices.allSatisfy(ingredients.indices.contains)
        }
    }
}

public struct Catalog: Codable, Equatable {
    public let version: Int
    public let revision: Int
    public let recipes: [Recipe]

    public enum ValidationError: Error {
        case invalidSnapshot
    }

    public static func load(_ data: Data) throws -> Catalog {
        guard data.count <= 2_000_000 else { throw ValidationError.invalidSnapshot }
        let snapshot = try JSONDecoder().decode(Self.self, from: data)
        guard snapshot.version == 1, snapshot.revision > 0,
              Set(snapshot.recipes.map(\.id)).count == snapshot.recipes.count,
              snapshot.recipes.allSatisfy({ recipe in
                  recipe.hasValidDetails &&
                  ["main", "dish", "accompaniment", "pantry"].contains(recipe.role) &&
                  recipe.id.range(of: "^[a-z0-9][a-z0-9-]{0,79}$", options: .regularExpression) != nil &&
                  !recipe.title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
                  !recipe.servings.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
                  recipe.minutes > 0 &&
                  !recipe.ingredients.isEmpty && !recipe.steps.isEmpty &&
                  (recipe.ingredients + recipe.steps).allSatisfy {
                      !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                  } &&
                  (recipe.role == "main" ? !recipe.meals.isEmpty : recipe.meals.isEmpty) &&
                  (recipe.role != "dish" || recipe.diets.isEmpty)
              }) else { throw ValidationError.invalidSnapshot }
        return snapshot
    }

    public func matching(meal: Meal, limit: Int?, diets: Set<Diet>) -> [Recipe] {
        recipes.filter { recipe in
            recipe.role == "main" && recipe.meals.contains(meal) &&
            (limit.map { recipe.minutes <= $0 } ?? true) && diets.isSubset(of: Set(recipe.diets))
        }
    }
}
