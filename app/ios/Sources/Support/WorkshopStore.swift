import Foundation
#if canImport(Network)
import Network
#endif
import Observation
import RecipeCore

@MainActor
@Observable
final class WorkshopStore {
    var state: WorkshopState {
        didSet { persist() }
    }
    private(set) var catalog: Catalog?
    private(set) var isOnline = false
    private(set) var isRefreshing = false
    private(set) var isSendingContribution = false
    private(set) var isSendingDiagnostics = false
    private(set) var catalogStatus = "Bundled catalog · available offline"
    private(set) var storageNotice: String?
    private(set) var contributionStatus: String?
    private(set) var diagnosticStatus: String?
    private(set) var isDemoCatalog = false
    private(set) var isLocalCatalog = false

    @ObservationIgnored private var storage: LocalStorage?
    @ObservationIgnored private var canPersist = true
    @ObservationIgnored private let stateFileName: String
    @ObservationIgnored private let catalogFileName: String
    @ObservationIgnored private let bundledCatalogData: Data?
    @ObservationIgnored private var approvedCatalog: Catalog?
#if canImport(Network)
    @ObservationIgnored private let monitor = NWPathMonitor()
#endif
    @ObservationIgnored private var diagnosticsTask: Task<Void, Never>?

    init(storageDirectory: URL? = nil, bundledCatalogData: Data? = nil) {
        self.bundledCatalogData = bundledCatalogData
        var restored = WorkshopState()
        var fileName = Self.demoRequested ? "state.demo.json" : "state.json"
        // The pre-approval cache may contain local synthetic data. Never adopt it
        // as an approved feed; loopback and UI-test caches remain separate.
        var cacheFileName = "catalog.approved.json"
#if DEBUG && targetEnvironment(simulator)
        if let session = Self.uiTestSession {
            fileName = "state.uitest.\(session).json"
            cacheFileName = "catalog.uitest.\(session).json"
        }
#endif
        stateFileName = fileName
        catalogFileName = cacheFileName
        do {
            let storage = try LocalStorage(directory: storageDirectory)
            self.storage = storage
            if let data = try storage.read(fileName) {
                restored = try JSONDecoder().decode(WorkshopState.self, from: data)
                restored.diagnostics.sanitizeAfterRestoring()
            }
        } catch {
            canPersist = false
            storageNotice = "Local settings could not be opened. Existing data has not been overwritten. Use Reset local data in Settings to start again."
        }
        state = restored
        loadCatalog()
#if canImport(Network)
        monitor.pathUpdateHandler = { [weak self] path in
            let online = path.status == .satisfied
            Task { @MainActor [weak self] in self?.isOnline = online }
        }
        monitor.start(queue: DispatchQueue(label: "local.recipeworkshop.connectivity"))
#endif
    }

    deinit {
#if canImport(Network)
        monitor.cancel()
#endif
        diagnosticsTask?.cancel()
    }

    var endpoint: URL? {
#if DEBUG
        LocalEndpoint.parse(state.localEndpoint)
#else
        nil
#endif
    }

    var isCatalogNetworkingAllowed: Bool {
#if DEBUG && targetEnvironment(simulator)
        if Self.uiTestSession != nil { return false }
#endif
        return !Self.demoRequested && !isDemoCatalog
    }

    var canRefreshCatalog: Bool {
        isCatalogNetworkingAllowed && !isRefreshing && isOnline
    }
    var canSendContribution: Bool {
        state.contribution.isValid && endpoint != nil && isOnline &&
        canPersist && storageNotice == nil && !isSendingContribution
    }
    var canSendDiagnostics: Bool {
        state.diagnostics.isEnabled && !state.diagnostics.events.isEmpty &&
        endpoint != nil && isOnline && !isSendingDiagnostics
    }

    func select(_ recipe: Recipe) {
        // Reopening an active cook uses its original offline snapshot.
        state.selectedRecipe = state.cooking?.recipe.id == recipe.id ? state.cooking?.recipe : recipe
        state.diagnostics.record(.recipeOpened)
    }

    func closeRecipe() {
        state.selectedRecipe = nil
    }

    func toggleFavorite(_ recipe: Recipe) {
        if state.favorites[recipe.id] == nil {
            state.favorites[recipe.id] = recipe.title
        } else {
            state.favorites.removeValue(forKey: recipe.id)
        }
    }

    func applyFilters(_ draft: FilterDraft, at date: Date) {
        state.apply(draft)
        let count = catalog.map { state.matchingRecipes(in: $0, for: draft.tab, at: date).count } ?? 0
        state.diagnostics.record(.filterMatches(count))
    }

    func chooseMeal(_ meal: Meal?, for tab: WorkshopTab, at date: Date) {
        var filters = state.filters(for: tab)
        filters.manualMeal = meal
        state.setFilters(filters, for: tab)
        applyFilters(FilterDraft(tab: tab, filters: filters), at: date)
    }

    func startCooking(_ recipe: Recipe) {
        if state.beginCooking(recipe) {
            state.diagnostics.record(.cookingStarted)
        }
    }

    func finishCooking() {
        state.cooking = nil
        state.diagnostics.record(.cookingFinished)
    }

    func setDiagnosticsEnabled(_ enabled: Bool) {
        if !enabled {
            diagnosticsTask?.cancel()
            diagnosticStatus = "Sharing is off. Pending diagnostics were deleted."
        }
        state.diagnostics.setEnabled(enabled)
    }

    func clearDiagnostics() {
        diagnosticsTask?.cancel()
        state.diagnostics.clear()
        diagnosticStatus = "Pending diagnostics deleted."
    }

    func clearContribution() {
        guard !isSendingContribution else { return }
        state.contribution = ContributionDraft()
        contributionStatus = nil
    }

    func submitContribution() async {
        guard canSendContribution, let endpoint else { return }
        let draft = state.contribution
        isSendingContribution = true
        contributionStatus = nil
        defer { isSendingContribution = false }
        do {
            let receipt = try await LocalService(endpoint: endpoint).submit(draft)
            state.lastReceipt = receipt.id
            if state.contribution == draft {
                state.contribution = ContributionDraft()
            }
            state.diagnostics.record(.contributionSent)
            contributionStatus = "Received by the local test service. Reference: \(receipt.id). This does not publish a recipe."
        } catch {
            state.diagnostics.record(.contributionFailed)
            contributionStatus = "Not sent or not confirmed. Your draft is still here. Retrying uses the same submission reference."
        }
    }

    func sendDiagnostics() {
        guard canSendDiagnostics, let endpoint else { return }
        let events = state.diagnostics.batch
        let generation = state.diagnostics.generation
        isSendingDiagnostics = true
        diagnosticStatus = nil
        diagnosticsTask = Task { [weak self] in
            guard let self else { return }
            defer {
                self.isSendingDiagnostics = false
                self.diagnosticsTask = nil
            }
            do {
                try await LocalService(endpoint: endpoint).send(events)
                try Task.checkCancellation()
                self.state.diagnostics.acknowledge(count: events.count, generation: generation)
                self.diagnosticStatus = "Diagnostics sent to your local test service."
            } catch is CancellationError {
                // Opt-out and Clear own the visible status and erase the queue.
            } catch {
                if self.state.diagnostics.isEnabled {
                    self.diagnosticStatus = "Not confirmed. Diagnostics remain on this device; retry only when you choose."
                }
            }
        }
    }

    func refreshAutomatically(at now: Date = Date(), using transport: (any CatalogTransport)? = nil) async {
        guard isCatalogNetworkingAllowed, endpoint == nil,
              transport != nil || isOnline,
              CatalogRefreshPolicy.isDue(lastAttempt: state.lastCatalogRefreshAttempt, now: now) else { return }
        await refresh(using: transport, at: now)
    }

    func refresh(using suppliedTransport: (any CatalogTransport)? = nil, at now: Date = Date()) async {
        guard !isRefreshing, isCatalogNetworkingAllowed else { return }
        let local = endpoint
        let isLocal = local != nil
        let cacheName = isLocal ? "catalog.local.json" : catalogFileName
        let previous = isLocal ? (isLocalCatalog ? catalog : nil) : approvedCatalog
        let transport: any CatalogTransport
        if let configured = suppliedTransport {
            transport = configured
        } else if let local {
            transport = LocalCatalogTransport(endpoint: local)
        } else {
            transport = ApprovedCatalogTransport()
        }
        isRefreshing = true
        if !isLocal { state.lastCatalogRefreshAttempt = now }
        defer { isRefreshing = false }
        do {
            let data = try await transport.fetch()
            let updated = try CatalogRefreshPolicy.validatedUpdate(data, replacing: previous)
            let unchanged = updated == previous
            guard let storage else { throw CatalogUpdateError.storageUnavailable }
            try storage.write(data, name: cacheName)
            catalog = updated
            isLocalCatalog = isLocal
            if !isLocal { approvedCatalog = updated }
            catalogStatus = "\(unchanged ? "Up to date" : "Updated") · revision \(updated.revision) · available offline"
            state.diagnostics.record(unchanged ? .catalogRefreshUnchanged : .catalogRefreshSucceeded)
        } catch {
            catalogStatus = "Refresh failed. Your previous offline catalog and cooking progress are unchanged."
            state.diagnostics.record(.catalogRefreshFailed)
        }
    }

    func resetLocalData() {
        guard !isSendingContribution, !isRefreshing else { return }
        diagnosticsTask?.cancel()
        do {
            let storage = try self.storage ?? LocalStorage()
            try storage.remove(stateFileName)
            try storage.remove(catalogFileName)
            try storage.remove("catalog.local.json")
            try storage.remove("catalog.json")
            self.storage = storage
            canPersist = true
            storageNotice = nil
            state = WorkshopState()
            contributionStatus = nil
            diagnosticStatus = nil
            loadCatalog()
        } catch {
            storageNotice = "Local data could not be reset. Please try again."
        }
    }

    private func persist() {
        guard canPersist, let storage else { return }
        do {
            try storage.write(JSONEncoder().encode(state), name: stateFileName)
            storageNotice = nil
        } catch {
            storageNotice = "These changes could not be saved. Keep the app open and try again before leaving."
        }
    }

    private func loadCatalog() {
        catalog = nil
        approvedCatalog = nil
        isDemoCatalog = false
        isLocalCatalog = false
#if DEBUG
        if Self.demoRequested {
            do {
                let data: Data
#if targetEnvironment(simulator)
                if Self.uiTestSession != nil,
                   let json = ProcessInfo.processInfo.environment["RECIPEWORKSHOP_UI_TEST_CATALOG"] {
                    // A tiny UTF-8 test-runner fixture, never a URL or Release resource.
                    guard json.utf8.count <= 32_768 else { throw CatalogUpdateError.storageUnavailable }
                    data = Data(json.utf8)
                } else {
                    guard let fixture = try storage?.read("catalog.demo.json") else {
                        throw CatalogUpdateError.storageUnavailable
                    }
                    data = fixture
                }
#else
                guard let fixture = try storage?.read("catalog.demo.json") else {
                    throw CatalogUpdateError.storageUnavailable
                }
                data = fixture
#endif
                catalog = try Catalog.load(data)
                isDemoCatalog = true
                catalogStatus = "Synthetic demo recipes · not approved for publication"
                return
            } catch {
                catalogStatus = "Demo fixture unavailable. The bundled rights-gated catalog is shown."
            }
        }
#endif
        let seed = bundledCatalogData ?? Bundle.main.url(forResource: "catalog", withExtension: "json")
            .flatMap { try? Data(contentsOf: $0) }
        if let data = seed {
            catalog = try? Catalog.load(data)
        }
        do {
            if let data = try storage?.read(catalogFileName) {
                catalog = try CatalogRefreshPolicy.validatedUpdate(data, replacing: catalog)
            }
            approvedCatalog = catalog
            if endpoint != nil, let data = try storage?.read("catalog.local.json") {
                catalog = try CatalogRefreshPolicy.validatedUpdate(data, replacing: nil)
                isLocalCatalog = true
            }
            catalogStatus = catalog.map {
                "Available offline · revision \($0.revision)"
            } ?? "Catalog unavailable. Try Refresh when online; your draft is kept on this device."
        } catch {
            approvedCatalog = catalog
            catalogStatus = "The downloaded catalog could not be opened. Showing the bundled catalog instead."
        }
    }

    private static var demoRequested: Bool {
#if DEBUG
#if targetEnvironment(simulator)
        if uiTestSession != nil,
           ProcessInfo.processInfo.environment["RECIPEWORKSHOP_UI_TEST_CATALOG"] != nil {
            return true
        }
#endif
        return ProcessInfo.processInfo.arguments.contains("--demo-catalog")
#else
        false
#endif
    }

#if DEBUG && targetEnvironment(simulator)
    private static var uiTestSession: String? {
        ProcessInfo.processInfo.environment["RECIPEWORKSHOP_UI_TEST_SESSION"]
            .flatMap(UUID.init(uuidString:))?.uuidString
    }
#endif
}

private struct LocalStorage {
    let directory: URL

    init(directory suppliedDirectory: URL? = nil) throws {
        var directory = try suppliedDirectory ?? FileManager.default.url(
            for: .applicationSupportDirectory, in: .userDomainMask,
            appropriateFor: nil, create: true
        ).appendingPathComponent("RecipeWorkshop", isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
#if os(iOS)
        var values = URLResourceValues()
        values.isExcludedFromBackup = true
        try directory.setResourceValues(values)
#endif
        self.directory = directory
    }

    func read(_ name: String) throws -> Data? {
        let url = directory.appendingPathComponent(name)
        guard FileManager.default.fileExists(atPath: url.path) else { return nil }
        return try Data(contentsOf: url)
    }

    func write(_ data: Data, name: String) throws {
#if os(iOS)
        try data.write(
            to: directory.appendingPathComponent(name),
            options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication]
        )
#else
        try data.write(to: directory.appendingPathComponent(name), options: .atomic)
#endif
    }

    func remove(_ name: String) throws {
        let url = directory.appendingPathComponent(name)
        if FileManager.default.fileExists(atPath: url.path) {
            try FileManager.default.removeItem(at: url)
        }
    }
}
