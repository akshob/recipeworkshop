import SwiftUI
import RecipeCore

@MainActor
struct BrowseView: View {
    @Bindable var store: WorkshopStore
    let date: Date
    let wide: Bool
    let savedOnly: Bool
    let editFilters: () -> Void
    let write: () -> Void
    let resume: () -> Void
    @FocusState private var searching: Bool

    private var tab: WorkshopTab { savedOnly ? .saved : .browse }
    private var filters: RecipeFilters { store.state.filters(for: tab) }
    private var search: Binding<String> {
        Binding(
            get: { (savedOnly ? store.state.savedShelf : store.state.explore)?.search ?? "" },
            set: {
                if savedOnly {
                    if store.state.savedShelf == nil { store.state.savedShelf = ShelfPreferences() }
                    store.state.savedShelf?.search = $0
                } else {
                    if store.state.explore == nil { store.state.explore = ShelfPreferences() }
                    store.state.explore?.search = $0
                }
            }
        )
    }

    private var recipes: [Recipe] {
        guard let catalog = store.catalog else { return [] }
        return store.state.matchingRecipes(in: catalog, for: tab, at: date)
    }

    private var unavailable: [(id: String, title: String)] {
        guard savedOnly else { return [] }
        let available = Set(store.catalog?.recipes.map(\.id) ?? [])
        return store.state.favorites
            .filter { !available.contains($0.key) }
            .map { (id: $0.key, title: $0.value) }
            .sorted { $0.title.localizedStandardCompare($1.title) == .orderedAscending }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                header
                if savedOnly {
                    SavedContinuity(store: store, resume: resume, write: write)
                }
                TextField("Search titles or ingredients", text: search)
                    .textFieldStyle(.roundedBorder)
                    .submitLabel(.search)
                    .focused($searching)
                    .onSubmit { searching = false }
                    .accessibilityLabel("Search titles or ingredients")
                    .accessibilityIdentifier(savedOnly ? "saved.search" : "explore.search")
                if !savedOnly {
                    Notice(text: store.catalogStatus, symbol: "arrow.down.circle")
                    HStack {
                        Text("Vegetarian only")
                            .font(.subheadline)
                        Spacer()
                        Button {
                            Task { await store.refresh() }
                        } label: {
                            Label(store.isRefreshing ? "Refreshing…" : "Refresh", systemImage: "arrow.clockwise")
                                .frame(minHeight: 44)
                        }
                        .disabled(!store.canRefreshCatalog)
                        .accessibilityIdentifier("catalog.refresh")
                        .accessibilityHint("Checks the approved recipe catalog. Offline content stays available. A configured Debug loopback service stays local.")
                    }
                }
                if recipes.isEmpty {
                    emptyState
                } else if wide {
                    HStack(alignment: .top, spacing: 28) {
                        recipeSection(title: "Dishes & accompaniments", recipes: recipes.filter { $0.role != "pantry" })
                            .frame(maxWidth: .infinity, alignment: .leading)
                        recipeSection(title: "Pantry staples", recipes: recipes.filter { $0.role == "pantry" })
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                } else {
                    recipeSection(title: "Dishes & accompaniments", recipes: recipes.filter { $0.role != "pantry" })
                    recipeSection(title: "Pantry staples", recipes: recipes.filter { $0.role == "pantry" })
                }
                if !unavailable.isEmpty {
                    VStack(alignment: .leading, spacing: 16) {
                        SectionEyebrow(text: "No longer in the catalog")
                        Text("These saves are kept so nothing disappears silently. An active cooking session keeps its own offline copy.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                        ForEach(unavailable, id: \.id) { saved in
                            HStack {
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(saved.title).font(.headline)
                                    Text("Unavailable").font(.caption).foregroundStyle(.secondary)
                                }
                                Spacer()
                                Button {
                                    store.state.favorites.removeValue(forKey: saved.id)
                                } label: {
                                    Image(systemName: "heart.slash")
                                        .frame(minWidth: 44, minHeight: 44)
                                }
                                .accessibilityLabel("Remove \(saved.title) from Saved")
                            }
                            Divider()
                        }
                    }
                }
                if !savedOnly {
                    Button("Write a recipe", systemImage: "square.and.pencil", action: write)
                        .frame(minHeight: 44)
                        .accessibilityIdentifier("explore.write")
                }
            }
            .padding(20)
            .frame(maxWidth: 1100, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .background(WorkshopTheme.paper)
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(savedOnly ? "Saved" : "Explore")
                .font(.largeTitle)
                .fontDesign(.serif)
                .accessibilityAddTraits(.isHeader)
            HStack(alignment: .top) {
                Text(savedOnly ? "Recipes to come back to. Saved on this device." : "Dishes, accompaniments and pantry staples. Always readable offline.")
                    .foregroundStyle(.secondary)
                Spacer()
                Button(action: editFilters) {
                    Label("Filters", systemImage: "slider.horizontal.3")
                        .frame(minHeight: 44)
                }
                .buttonStyle(.bordered)
                .accessibilityIdentifier("shelf.filters")
                .accessibilityValue("\(filters.activeFilterCount) active filters")
            }
            MealMenu(selection: filters.manualMeal, current: filters.meal(at: date), isToday: false) {
                store.chooseMeal($0, for: tab, at: date)
            }
            Text("Meal, time, dietary choices and search stay in \(tab.title). Today and the other shelf are unchanged.")
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
    }

    @ViewBuilder
    private func recipeSection(title: String, recipes: [Recipe]) -> some View {
        if !recipes.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                SectionEyebrow(text: title)
                ForEach(recipes) { recipe in
                    RecipeRow(
                        recipe: recipe,
                        isSaved: store.state.favorites[recipe.id] != nil,
                        open: { store.select(recipe) },
                        save: { store.toggleFavorite(recipe) }
                    )
                }
            }
        }
    }

    private var emptyState: some View {
        let noSaves = savedOnly && store.state.favorites.isEmpty
        let noCatalog = store.catalog?.recipes.isEmpty != false
        return ShelfEmptyState(
            title: noSaves ? "Keep a place for a favorite." : (noCatalog ? "Your cookbook starts here." : "No recipes match."),
            message: noSaves
                ? "Tap a recipe’s heart to keep it here. No account needed."
                : (noCatalog ? "No recipes yet. Start a private draft while the collection grows." : "Try another search or change your filters."),
            symbol: savedOnly ? "heart" : "book.closed",
            actionTitle: noCatalog ? "Write a recipe" : (noSaves ? "Explore recipes" : "Clear search & filters"),
            action: {
                if noCatalog {
                    write()
                } else if noSaves {
                    store.state.tab = .browse
                } else {
                    search.wrappedValue = ""
                    store.state.setFilters(RecipeFilters(), for: tab)
                }
            }
        )
    }
}

struct RecipeRow: View {
    let recipe: Recipe
    let isSaved: Bool
    let open: () -> Void
    let save: () -> Void

    var body: some View {
        HStack(spacing: 8) {
            Button(action: open) {
                VStack(alignment: .leading, spacing: 8) {
                    RecipePhoto(recipe: recipe, height: 110)
                    Text(recipe.title)
                        .font(.title3.weight(.medium))
                        .fontDesign(.serif)
                        .foregroundStyle(.primary)
                        .multilineTextAlignment(.leading)
                    RecipeMetadata(recipe: recipe)
                    if recipe.role == "dish" {
                        Text(recipe.roleTitle).font(.caption).foregroundStyle(.secondary)
                    }
                    if !recipe.diets.isEmpty {
                        Text(recipe.diets.map(\.title).joined(separator: " · "))
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                }
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .padding(.vertical, 16)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .combine)
            .accessibilityHint("Opens the full recipe.")
            .accessibilityIdentifier("recipe.open.\(recipe.id)")
            Button(action: save) {
                Image(systemName: isSaved ? "heart.fill" : "heart")
                    .frame(minWidth: 44, minHeight: 44)
            }
            .accessibilityLabel("\(isSaved ? "Unsave" : "Save") \(recipe.title)")
            .accessibilityIdentifier("recipe.save.\(recipe.id)")
        }
        .padding(.horizontal, 16)
        .background(WorkshopTheme.surface, in: RoundedRectangle(cornerRadius: 16))
    }
}
