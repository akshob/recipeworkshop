import SwiftUI
import RecipeCore

@MainActor
struct TodayView: View {
    @Bindable var store: WorkshopStore
    let date: Date
    let wide: Bool
    let editFilters: () -> Void
    let write: () -> Void
    let resume: () -> Void

    private var matches: [Recipe] {
        store.catalog.map { store.state.filters.today(in: $0, at: date) } ?? []
    }

    private var fallback: [Recipe] {
        store.catalog.map { store.state.filters.otherDishesAndPantry(in: $0, at: date) } ?? []
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                ViewThatFits(in: .horizontal) {
                    HStack(alignment: .center) {
                        mealHeading
                        Spacer(minLength: 16)
                        filterButton
                    }
                    VStack(alignment: .leading, spacing: 12) {
                        mealHeading
                        filterButton
                    }
                }
                if let recipe = matches.first {
                    recommendation(recipe)
                    if matches.count > 1 {
                        SectionEyebrow(text: "Also for \(store.state.filters.meal(at: date).title)")
                        ForEach(Array(matches.prefix(3).dropFirst())) { recipe in
                            RecipeRow(
                                recipe: recipe,
                                isSaved: store.state.favorites[recipe.id] != nil,
                                open: { store.select(recipe) },
                                save: { store.toggleFavorite(recipe) }
                            )
                        }
                        if matches.count > 3 {
                            Text("Showing 3 of \(matches.count) matches. Explore the shelf for more.")
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                    }
                } else {
                    emptyState
                    if !fallback.isEmpty {
                        VStack(alignment: .leading, spacing: 16) {
                            SectionEyebrow(text: "Other dishes & pantry")
                                .accessibilityIdentifier("today.other-recipes")
                            Text("Not \(store.state.filters.meal(at: date).title.lowercased()) matches. These recipes still meet your time and dietary filters.")
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                            fallbackSection("Other dishes", recipes: fallback.filter { $0.role != "pantry" })
                            fallbackSection("Pantry staples", recipes: fallback.filter { $0.role == "pantry" })
                        }
                    }
                }
                VStack(alignment: .leading, spacing: 12) {
                    Text("South Indian vegetarian recipes")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                    Divider()
                    Button {
                        store.state.tab = .browse
                    } label: {
                        HStack {
                            Text("Explore dishes & pantry staples")
                                .font(.headline)
                                .multilineTextAlignment(.leading)
                            Spacer()
                            Image(systemName: "arrow.right")
                        }
                        .frame(minHeight: 44)
                    }
                }
                SavedContinuity(store: store, resume: resume, write: write)
            }
            .padding(20)
            .frame(maxWidth: 1100, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .background(WorkshopTheme.paper)
    }

    @ViewBuilder
    private func fallbackSection(_ title: String, recipes: [Recipe]) -> some View {
        if !recipes.isEmpty {
            SectionEyebrow(text: title)
            ForEach(recipes) { recipe in
                RecipeRow(
                    recipe: recipe, isSaved: store.state.favorites[recipe.id] != nil,
                    open: { store.select(recipe) }, save: { store.toggleFavorite(recipe) }
                )
            }
        }
    }

    private var mealHeading: some View {
        VStack(alignment: .leading, spacing: 4) {
            SectionEyebrow(text: store.state.filters.manualMeal == nil ? "Auto · local time" : "Your meal")
                .foregroundStyle(.secondary)
            MealMenu(
                selection: store.state.filters.manualMeal,
                current: store.state.filters.meal(at: date)
            ) {
                store.chooseMeal($0, for: .today, at: date)
            }
            .tint(WorkshopTheme.ink)
        }
    }

    private var filterButton: some View {
        Button(action: editFilters) {
            Label(filterTitle, systemImage: "slider.horizontal.3")
                .font(.subheadline.weight(.semibold))
                .padding(.horizontal, 12)
                .frame(minHeight: 44)
        }
        .buttonStyle(.bordered)
        .clipShape(Capsule())
        .accessibilityIdentifier("shelf.filters")
        .accessibilityValue("\(store.state.filters.activeFilterCount) active filters")
    }

    private var filterTitle: String {
        let filters = store.state.filters
        let count = filters.activeFilterCount
        return count == 0 ? "Filters" : "Filters · \(count)"
    }

    private func recommendation(_ recipe: Recipe) -> some View {
        ViewThatFits(in: .horizontal) {
            if wide {
                HStack(spacing: 0) {
                    if recipe.bundledPhoto != nil {
                        RecipePhoto(recipe: recipe, height: 320)
                            .frame(maxWidth: .infinity)
                    }
                    recommendationText(recipe)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            VStack(alignment: .leading, spacing: 0) {
                RecipePhoto(recipe: recipe)
                recommendationText(recipe)
            }
        }
        .background(WorkshopTheme.surface)
        .clipShape(RoundedRectangle(cornerRadius: 20))
    }

    private func recommendationText(_ recipe: Recipe) -> some View {
        VStack(alignment: .leading, spacing: 16) {
            SectionEyebrow(text: matches.count == 1 ? "One match" : "\(matches.count) matches · a place to start")
                .foregroundStyle(WorkshopTheme.accent)
            Text(recipe.title)
                .font(.largeTitle)
                .fontDesign(.serif)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            RecipeMetadata(recipe: recipe)
            if let summary = recipe.summary, !summary.isEmpty {
                Text(summary).lineSpacing(4)
            } else {
                Text(recipe.roleTitle)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }
            HStack(spacing: 12) {
                Button("View recipe") { store.select(recipe) }
                    .buttonStyle(PrimaryAction())
                    .accessibilityIdentifier("recipe.open.\(recipe.id)")
                Button {
                    store.toggleFavorite(recipe)
                } label: {
                    Image(systemName: store.state.favorites[recipe.id] == nil ? "heart" : "heart.fill")
                        .frame(minWidth: 44, minHeight: 52)
                }
                .buttonStyle(.plain)
                .overlay(RoundedRectangle(cornerRadius: 12).stroke(WorkshopTheme.accent.opacity(0.7)))
                .accessibilityLabel(store.state.favorites[recipe.id] == nil ? "Save recipe" : "Remove saved recipe")
            }
        }
        .padding(24)
    }

    private var emptyState: some View {
        let emptyCatalog = store.catalog?.recipes.isEmpty != false
        return ShelfEmptyState(
            title: emptyCatalog ? "Your cookbook starts here." : "Nothing for this meal yet.",
            message: emptyCatalog
                ? "No recipes yet. Write a recipe and keep a private draft on this device."
                : "There are no \(store.state.filters.meal(at: date).title.lowercased()) matches for these choices. Change the meal above, adjust filters, or explore the independent kitchen index.",
            symbol: emptyCatalog ? "leaf" : "sun.horizon",
            actionTitle: emptyCatalog ? "Write a recipe" : "Change filters",
            actionIdentifier: emptyCatalog ? "empty.write" : "empty.filters",
            action: {
                if emptyCatalog { write() } else { editFilters() }
            }
        )
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
