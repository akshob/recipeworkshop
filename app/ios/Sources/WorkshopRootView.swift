import SwiftUI
import UIKit
import RecipeCore

@MainActor
struct WorkshopRootView: View {
    @Bindable var store: WorkshopStore
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @Environment(\.scenePhase) private var scenePhase
    @State private var date = Date()
    @State private var filterDraft: FilterDraft?
    @State private var presentedSheet: SecondarySheet?
    @State private var showCooking: Bool
    @State private var clockGeneration = UUID()

    init(store: WorkshopStore) {
        self.store = store
        _showCooking = State(initialValue: store.state.cooking != nil)
    }

    var body: some View {
        GeometryReader { geometry in
            let wide = geometry.size.width >= 760 && !dynamicTypeSize.isAccessibilitySize
            NavigationStack {
                Group {
                    if showCooking, let progress = store.state.cooking {
                        CookingView(
                            store: store, progress: progress, wide: wide,
                            onFinish: {
                                store.finishCooking()
                                showCooking = false
                            }
                        )
                    } else if let recipe = store.state.selectedRecipe {
                        RecipeDetailView(
                            store: store, recipe: recipe, wide: wide,
                            startCooking: {
                                store.startCooking(recipe)
                                showCooking = true
                            }
                        )
                    } else {
                        HStack(spacing: 0) {
                            tabs(wide: wide && filterDraft == nil)
                                .frame(maxWidth: .infinity)
                                .disabled(filterDraft != nil)
                            if wide, filterDraft != nil {
                                Divider()
                                filterEditor
                                    .frame(maxWidth: .infinity)
                            }
                        }
                    }
                }
                .background(WorkshopTheme.paper)
                .foregroundStyle(showCooking ? WorkshopTheme.cream : WorkshopTheme.ink)
                .safeAreaInset(edge: .top, spacing: 0) {
                    if let notice = store.storageNotice {
                        Notice(text: notice, symbol: "exclamationmark.triangle")
                            .padding(.horizontal)
                    }
                    if store.isDemoCatalog || store.isLocalCatalog {
                        Label(
                            store.isDemoCatalog ? "Synthetic demo · not approved recipes" : "Local test catalog · synthetic",
                            systemImage: "testtube.2"
                        )
                            .font(.caption.weight(.semibold))
                            .frame(maxWidth: .infinity)
                            .padding(8)
                            .background(WorkshopTheme.brass)
                            .foregroundStyle(WorkshopTheme.cookingPaper)
                    }
                }
                .navigationTitle(screenTitle)
                .navigationBarTitleDisplayMode(.inline)
                .toolbarBackground(
                    showCooking ? WorkshopTheme.cookingPaper : WorkshopTheme.paper, for: .navigationBar
                )
                .toolbarBackground(.visible, for: .navigationBar)
                .toolbarColorScheme(showCooking ? .dark : nil, for: .navigationBar)
                .tint(showCooking ? WorkshopTheme.brass : WorkshopTheme.accent)
                .toolbar { navigationControls }
                .sheet(item: $presentedSheet) { sheet in
                    switch sheet {
                    case .settings: WorkshopSettingsView(store: store)
                    case .contribute: ContributionView(store: store)
                    }
                }
                .sheet(isPresented: Binding(
                    get: { filterDraft != nil && !wide },
                    set: { _ in }
                )) {
                    NavigationStack {
                        filterEditor
                            .navigationBarHidden(true)
                    }
                    .interactiveDismissDisabled()
                    .presentationDetents([.large])
                }
            }
        }
        .task(id: scenePhase == .active && store.isOnline) {
            guard scenePhase == .active && store.isOnline else { return }
            await store.refreshAutomatically()
        }
        .task(id: clockGeneration) {
            guard scenePhase == .active else { return }
            while !Task.isCancelled {
                date = Date()
                guard let boundary = Meal.nextBoundary(after: date) else { return }
                do {
                    try await Task.sleep(for: .seconds(max(0.1, boundary.timeIntervalSinceNow)))
                } catch {
                    return
                }
            }
        }
        .onChange(of: scenePhase) { _, _ in
            rescheduleClock()
        }
        .onReceive(NotificationCenter.default.publisher(for: .NSSystemTimeZoneDidChange)) { _ in
            rescheduleClock()
        }
        .onReceive(NotificationCenter.default.publisher(for: UIApplication.significantTimeChangeNotification)) { _ in
            rescheduleClock()
        }
        .onChange(of: store.state.cooking?.recipe.id) { _, id in
            if id == nil { showCooking = false }
        }
    }

    private func rescheduleClock() {
        date = Date()
        clockGeneration = UUID()
    }

    private var screenTitle: String {
        if showCooking, store.state.cooking != nil { return "Cooking" }
        if store.state.selectedRecipe != nil { return "Recipe" }
        return store.state.tab.title
    }

    @ToolbarContentBuilder
    private var navigationControls: some ToolbarContent {
        if showCooking, store.state.cooking != nil {
            ToolbarItem(placement: .topBarLeading) {
                Button {
                    store.state.selectedRecipe = store.state.cooking?.recipe
                    showCooking = false
                } label: {
                    Label("Recipe", systemImage: "chevron.backward")
                }
                .accessibilityHint("Your step and ingredient checklist are kept.")
                .accessibilityIdentifier("cooking.close")
            }
        } else if store.state.selectedRecipe != nil {
            ToolbarItem(placement: .topBarLeading) {
                Button {
                    store.closeRecipe()
                } label: {
                    Label(store.state.tab.title, systemImage: "chevron.backward")
                }
                .accessibilityIdentifier("recipe.close")
            }
        }
        if let recipe = showCooking ? store.state.cooking?.recipe : store.state.selectedRecipe {
            ToolbarItem(placement: .topBarTrailing) {
                Button {
                    store.toggleFavorite(recipe)
                } label: {
                    Image(systemName: store.state.favorites[recipe.id] == nil ? "heart" : "heart.fill")
                }
                .accessibilityLabel(store.state.favorites[recipe.id] == nil ? "Save recipe" : "Remove saved recipe")
                .accessibilityIdentifier("recipe.favorite")
                .accessibilityValue(store.state.favorites[recipe.id] == nil ? "Not saved" : "Saved")
            }
        }
        ToolbarItem(placement: .topBarTrailing) {
            Menu {
                Button("Contribute a recipe", systemImage: "square.and.pencil") {
                    presentedSheet = .contribute
                }
                .accessibilityIdentifier("navigation.write")
                Button("Settings", systemImage: "gearshape") {
                    presentedSheet = .settings
                }
                .accessibilityIdentifier("navigation.settings")
            } label: {
                Image(systemName: "ellipsis.circle")
            }
            .accessibilityLabel("More options")
            .accessibilityIdentifier("navigation.more")
            .disabled(filterDraft != nil)
        }
    }

    private func tabs(wide: Bool) -> some View {
        TabView(selection: $store.state.tab) {
            TodayView(
                store: store, date: date, wide: wide, editFilters: openFilters,
                write: { presentedSheet = .contribute }, resume: { showCooking = true }
            )
                .tag(WorkshopTab.today)
                .tabItem { Label("Today", systemImage: WorkshopTab.today.symbol) }
            BrowseView(
                store: store, date: date, wide: wide, savedOnly: false, editFilters: openFilters,
                write: { presentedSheet = .contribute }, resume: { showCooking = true }
            )
                .tag(WorkshopTab.browse)
                .tabItem { Label("Explore", systemImage: WorkshopTab.browse.symbol) }
            BrowseView(
                store: store, date: date, wide: wide, savedOnly: true, editFilters: openFilters,
                write: { presentedSheet = .contribute }, resume: { showCooking = true }
            )
                .tag(WorkshopTab.saved)
                .tabItem { Label("Saved", systemImage: WorkshopTab.saved.symbol) }
        }
    }

    private func openFilters() {
        filterDraft = FilterDraft(tab: store.state.tab, filters: store.state.filters(for: store.state.tab))
    }

    private var filterEditor: some View {
        FilterEditor(
            filters: Binding(
                get: { filterDraft?.filters ?? store.state.filters(for: store.state.tab) },
                set: { filterDraft?.filters = $0 }
            ),
            scope: filterScope,
            matchCount: filterMatchCount,
            apply: {
                if let filterDraft { store.applyFilters(filterDraft, at: date) }
                filterDraft = nil
            },
            close: { filterDraft = nil }
        )
    }

    private var filterScope: String { (filterDraft?.tab ?? store.state.tab).title }

    private var filterMatchCount: Int {
        guard let draft = filterDraft, let catalog = store.catalog else { return 0 }
        return store.state.matchingRecipes(
            in: catalog, for: draft.tab, at: date, filters: draft.filters
        ).count
    }
}

private enum SecondarySheet: String, Identifiable {
    case settings, contribute
    var id: String { rawValue }
}
