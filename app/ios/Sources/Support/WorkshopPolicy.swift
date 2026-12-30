import Foundation
import RecipeCore

extension Recipe {
    var bundledPhotoName: String? {
        guard let photo,
              photo.range(of: #"\Arecipe_[a-z0-9_]{1,64}\z"#, options: .regularExpression) != nil else { return nil }
        return photo
    }
}

struct RecipeFilters: Codable, Equatable {
    var manualMeal: Meal?
    var maximumMinutes: Int?
    var diets: Set<Diet> = []

    func meal(at date: Date) -> Meal {
        manualMeal ?? Meal.current(at: date)
    }

    func today(in catalog: Catalog, at date: Date) -> [Recipe] {
        catalog.matching(meal: meal(at: date), limit: maximumMinutes, diets: diets)
    }

    func otherDishesAndPantry(in catalog: Catalog, at date: Date) -> [Recipe] {
        guard today(in: catalog, at: date).isEmpty else { return [] }
        var fallback = self
        fallback.manualMeal = nil
        return fallback.browse(in: catalog)
    }

    func browse(in catalog: Catalog) -> [Recipe] {
        catalog.recipes.filter { recipe in
            (manualMeal.map { recipe.meals.contains($0) } ?? true) &&
            (maximumMinutes.map { recipe.minutes <= $0 } ?? true) &&
            diets.isSubset(of: Set(recipe.diets))
        }
    }

    var hasRestrictions: Bool {
        manualMeal != nil || maximumMinutes != nil || !diets.isEmpty
    }

    var activeFilterCount: Int { diets.count + (maximumMinutes == nil ? 0 : 1) }
}

enum WorkshopTab: String, CaseIterable, Codable {
    case today, browse, saved

    // Keep the persisted "browse" value compatible with existing installations.
    var title: String { self == .browse ? "Explore" : rawValue.capitalized }
    var symbol: String {
        switch self {
        case .today: return "sun.max"
        case .browse: return "magnifyingglass"
        case .saved: return "heart"
        }
    }
}

struct ShelfPreferences: Codable, Equatable {
    var filters = RecipeFilters()
    var search = ""
}

struct FilterDraft: Equatable {
    let tab: WorkshopTab
    var filters: RecipeFilters
}

struct PreparationChecklist: Codable, Equatable {
    let recipe: Recipe
    var checkedIngredients: Set<Int> = []
}

struct CookingProgress: Codable, Equatable {
    let recipe: Recipe
    var step: Int = 0
    var checkedIngredients: Set<Int> = []

    var safeStep: Int { min(max(0, step), max(0, recipe.steps.count - 1)) }

    mutating func move(by offset: Int) {
        step = min(max(0, safeStep + offset), max(0, recipe.steps.count - 1))
    }

    mutating func toggleIngredient(_ index: Int) {
        guard recipe.ingredients.indices.contains(index) else { return }
        if !checkedIngredients.insert(index).inserted {
            checkedIngredients.remove(index)
        }
    }

    // Never infer associations from prose or assign quantities to a step.
    var currentIngredientIndices: [Int]? {
        guard let mapping = recipe.stepIngredients,
              mapping.count == recipe.steps.count,
              mapping.allSatisfy({
                  Set($0).count == $0.count && $0.allSatisfy { recipe.ingredients.indices.contains($0) }
              }),
              mapping.indices.contains(safeStep) else { return nil }
        return mapping[safeStep]
    }
}

enum DiagnosticAction: String, CaseIterable {
    case recipeOpened, cookingStarted, cookingFinished
    case catalogRefreshSucceeded, catalogRefreshUnchanged, catalogRefreshFailed
    case contributionSent, contributionFailed
    case filterMatchesZero, filterMatchesOne, filterMatchesTwo, filterMatchesMany

    var event: TelemetryEvent {
        let pair: (String, String)
        switch self {
        case .recipeOpened: pair = ("recipe_open", "success")
        case .cookingStarted: pair = ("cooking_start", "success")
        case .cookingFinished: pair = ("cooking_finish", "success")
        case .catalogRefreshSucceeded: pair = ("catalog_refresh", "success")
        case .catalogRefreshUnchanged: pair = ("catalog_refresh", "unchanged")
        case .catalogRefreshFailed: pair = ("catalog_refresh", "failure")
        case .contributionSent: pair = ("submission", "success")
        case .contributionFailed: pair = ("submission", "failure")
        case .filterMatchesZero: pair = ("filter_matches", "zero")
        case .filterMatchesOne: pair = ("filter_matches", "one")
        case .filterMatchesTwo: pair = ("filter_matches", "two")
        case .filterMatchesMany: pair = ("filter_matches", "three_plus")
        }
        return TelemetryEvent(name: pair.0, value: pair.1, platform: "ios")
    }

    static func filterMatches(_ count: Int) -> Self {
        switch count {
        case ...0: return .filterMatchesZero
        case 1: return .filterMatchesOne
        case 2: return .filterMatchesTwo
        default: return .filterMatchesMany
        }
    }
}

struct DiagnosticQueue: Codable {
    private(set) var isEnabled = false
    private(set) var events: [TelemetryEvent] = []
    private(set) var generation = UUID()
    static let maximumCount = 100
    static let maximumBatchCount = 25

    var batch: [TelemetryEvent] { Array(events.prefix(Self.maximumBatchCount)) }

    mutating func setEnabled(_ enabled: Bool) {
        isEnabled = enabled
        if !enabled {
            clear()
        }
    }

    mutating func record(_ action: DiagnosticAction) {
        guard isEnabled else { return }
        events.append(action.event)
        if events.count > Self.maximumCount {
            events.removeFirst(events.count - Self.maximumCount)
            generation = UUID()
        }
    }

    mutating func clear() {
        events.removeAll()
        generation = UUID()
    }

    mutating func acknowledge(count: Int, generation sentGeneration: UUID) {
        guard isEnabled, generation == sentGeneration else { return }
        events.removeFirst(min(max(0, count), events.count))
    }

    mutating func sanitizeAfterRestoring() {
        guard isEnabled else {
            clear()
            return
        }
        let allowed = DiagnosticAction.allCases.map(\.event)
        events = Array(events.filter {
            candidate in allowed.contains {
                $0.name == candidate.name && $0.value == candidate.value && candidate.platform == "ios"
            }
        }.suffix(Self.maximumCount))
    }
}

struct WorkshopState: Codable {
    var filters = RecipeFilters()
    // Optional for backwards-compatible decoding of existing local state.
    var explore: ShelfPreferences?
    var savedShelf: ShelfPreferences?
    var favorites: [String: String] = [:]
    var tab = WorkshopTab.today
    var selectedRecipe: Recipe?
    var cooking: CookingProgress?
    var preparation: PreparationChecklist?
    var contribution = ContributionDraft()
    var diagnostics = DiagnosticQueue()
    var localEndpoint = ""
    var lastReceipt: String?
    var lastCatalogRefreshAttempt: Date?

    func checkedIngredients(for recipe: Recipe) -> Set<Int> {
        if cooking?.recipe == recipe { return cooking?.checkedIngredients ?? [] }
        if preparation?.recipe == recipe { return preparation?.checkedIngredients ?? [] }
        return []
    }

    mutating func toggleIngredient(_ index: Int, for recipe: Recipe) {
        guard recipe.ingredients.indices.contains(index) else { return }
        if cooking?.recipe == recipe {
            cooking?.toggleIngredient(index)
        } else {
            if preparation?.recipe != recipe {
                preparation = PreparationChecklist(recipe: recipe)
            }
            if preparation?.checkedIngredients.contains(index) == true {
                preparation?.checkedIngredients.remove(index)
            } else {
                preparation?.checkedIngredients.insert(index)
            }
        }
    }

    // Returns true only for a new session, not a resume.
    @discardableResult
    mutating func beginCooking(_ recipe: Recipe) -> Bool {
        guard !recipe.steps.isEmpty, cooking?.recipe.id != recipe.id else { return false }
        cooking = CookingProgress(recipe: recipe, checkedIngredients: checkedIngredients(for: recipe))
        if preparation?.recipe == recipe { preparation = nil }
        return true
    }

    func filters(for tab: WorkshopTab) -> RecipeFilters {
        switch tab {
        case .today: return filters
        case .browse: return explore?.filters ?? RecipeFilters()
        case .saved: return savedShelf?.filters ?? RecipeFilters()
        }
    }

    // One result set for shelf rows, draft counts and applied-filter metrics.
    // The draft changes only filters; the originating shelf's query and saves
    // continue to apply, while Today remains independent of either search.
    func matchingRecipes(
        in catalog: Catalog, for tab: WorkshopTab, at date: Date,
        filters draftFilters: RecipeFilters? = nil
    ) -> [Recipe] {
        let filters = draftFilters ?? self.filters(for: tab)
        if tab == .today { return filters.today(in: catalog, at: date) }
        let search = (tab == .saved ? savedShelf : explore)?.search ?? ""
        return filters.browse(in: catalog).filter { recipe in
            (tab != .saved || favorites[recipe.id] != nil) &&
            (search.isEmpty || ([recipe.title] + recipe.ingredients).joined(separator: " ")
                .localizedCaseInsensitiveContains(search))
        }
    }

    mutating func setFilters(_ value: RecipeFilters, for tab: WorkshopTab) {
        switch tab {
        case .today: filters = value
        case .browse:
            if explore == nil { explore = ShelfPreferences() }
            explore?.filters = value
        case .saved:
            if savedShelf == nil { savedShelf = ShelfPreferences() }
            savedShelf?.filters = value
        }
    }

    mutating func apply(_ draft: FilterDraft) {
        var value = draft.filters
        // A meal menu is instant, not part of the time/diet transaction.
        value.manualMeal = filters(for: draft.tab).manualMeal
        setFilters(value, for: draft.tab)
    }

    var contributionReadyForReview: Bool {
        let draft = contribution
        return [
            (draft.title, 160), (draft.ingredients, 4000), (draft.steps, 6000)
        ].allSatisfy { value, maximum in
            !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
            value.utf8.count <= maximum
        }
    }
}

enum LocalEndpoint {
    static func parse(_ text: String) -> URL? {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let components = URLComponents(string: trimmed),
              components.scheme == "http",
              components.host == "127.0.0.1",
              components.user == nil, components.password == nil,
              components.query == nil, components.fragment == nil,
              components.path.isEmpty || components.path == "/",
              let port = components.port, (1...65535).contains(port),
              let url = components.url else { return nil }
        return url
    }
}

protocol CatalogTransport {
    func fetch() async throws -> Data
}
