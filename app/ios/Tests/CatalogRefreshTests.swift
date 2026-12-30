import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif
import XCTest
import RecipeCore
#if canImport(RecipeWorkshopPolicy)
@testable import RecipeWorkshopPolicy
#else
@testable import RecipeWorkshop
#endif

final class CatalogRefreshTests: XCTestCase {
    func testHTTPSCatalogRejectsEveryOtherEndpointBeforeNetworking() async throws {
        for address in [
            "http://recipeworkshop.in/catalog/v1/recipes.json",
            "https://www.recipeworkshop.in/catalog/v1/recipes.json",
            "https://recipeworkshop.in/other.json",
            "https://recipeworkshop.in/catalog/v1/recipes.json?query=1",
            "https://recipeworkshop.in/catalog/v1/recipes.json#fragment",
            "https://user@recipeworkshop.in/catalog/v1/recipes.json",
            "https://recipeworkshop.in:443/catalog/v1/recipes.json",
            "https://example.invalid/catalog/v1/recipes.json"
        ] {
            do {
                _ = try await ApprovedCatalogTransport(url: XCTUnwrap(URL(string: address))).fetch()
                XCTFail("Unapproved URL must not create a request: \(address)")
            } catch CatalogTransportError.invalidEndpoint {
                // Expected, without networking.
            }
        }
    }

    func testResponseAndStreamingBoundsRejectBadOrOversizedDownloads() throws {
        let url = try XCTUnwrap(URL(string: ApprovedCatalogTransport.address))
        func response(_ code: Int, url: URL, length: Int = 20) throws -> HTTPURLResponse {
            try XCTUnwrap(HTTPURLResponse(
                url: url, statusCode: code, httpVersion: "HTTP/1.1",
                headerFields: ["Content-Length": "\(length)", "Content-Type": "application/json"]
            ))
        }
        XCTAssertNoThrow(try CatalogTransferPolicy.validate(response(200, url: url), expectedURL: url))
        for status in [204, 301, 302, 307, 308, 404, 500] {
            XCTAssertThrowsError(try CatalogTransferPolicy.validate(response(status, url: url), expectedURL: url))
        }
        let other = try XCTUnwrap(URL(string: "https://example.invalid/catalog.json"))
        XCTAssertThrowsError(try CatalogTransferPolicy.validate(response(200, url: other), expectedURL: url))
        XCTAssertThrowsError(try CatalogTransferPolicy.validate(
            response(200, url: url, length: 2_000_001), expectedURL: url
        ))
        var buffer = CatalogDownloadBuffer()
        try buffer.append(Data(repeating: 1, count: 1_000_000))
        try buffer.append(Data(repeating: 2, count: 1_000_000))
        XCTAssertEqual(buffer.data.count, 2_000_000)
        XCTAssertThrowsError(try buffer.append(Data([3])))
        XCTAssertEqual(buffer.data.count, 2_000_000)
    }

    func testRedirectDelegateNeverFollowsEvenSameHostRedirect() throws {
        let url = try XCTUnwrap(URL(string: ApprovedCatalogTransport.address))
        let delegate = BoundedCatalogDownload(expectedURL: url)
        let session = URLSession(configuration: .ephemeral)
        defer { session.invalidateAndCancel() }
        let task = session.dataTask(with: url) // Never resumed: no network.
        let response = try XCTUnwrap(HTTPURLResponse(url: url, statusCode: 302, httpVersion: nil, headerFields: nil))
        var called = false
        delegate.urlSession(session, task: task, willPerformHTTPRedirection: response, newRequest: URLRequest(url: url)) {
            called = true
            XCTAssertNil($0)
        }
        XCTAssertTrue(called)
        task.cancel()
    }

    func testThrottleHasSixHourBoundaryAndRecoversFromClockRollback() {
        let now = Date(timeIntervalSince1970: 1_000_000)
        XCTAssertTrue(CatalogRefreshPolicy.isDue(lastAttempt: nil, now: now))
        XCTAssertFalse(CatalogRefreshPolicy.isDue(lastAttempt: now, now: now))
        XCTAssertFalse(CatalogRefreshPolicy.isDue(lastAttempt: now, now: now.addingTimeInterval(21_599)))
        XCTAssertTrue(CatalogRefreshPolicy.isDue(lastAttempt: now, now: now.addingTimeInterval(21_600)))
        XCTAssertTrue(CatalogRefreshPolicy.isDue(lastAttempt: now, now: now.addingTimeInterval(-1)))
    }

    @MainActor
    func testRefreshKeepsSnapshotsAndCacheAcrossEmptyBadOlderChangedAndOfflineResponses() async throws {
        let directory = try testDirectory()
        let seed = snapshot(revision: 2)
        let store = WorkshopStore(storageDirectory: directory, bundledCatalogData: seed)
        let recipe = try XCTUnwrap(store.catalog?.recipes.first)
        store.select(recipe)
        store.toggleFavorite(recipe)
        store.startCooking(recipe)
        store.state.cooking?.move(by: 1)
        store.state.cooking?.toggleIngredient(0)
        store.state.contribution.title = "Local draft kept offline"
        let progress = store.state.cooking
        let update = snapshot(revision: 200_000_000, title: "Updated test title")
        await store.refresh(using: StubCatalogTransport(.success(update)))
        XCTAssertEqual(store.catalog?.revision, 200_000_000)
        XCTAssertEqual(store.state.selectedRecipe, recipe)
        XCTAssertEqual(store.state.cooking, progress)
        let cache = directory.appendingPathComponent("catalog.approved.json")
        let failures: [Result<Data, Error>] = [
            .success(Data(#"{"version":1,"revision":200000001,"recipes":[]}"#.utf8)),
            .success(Data("not JSON".utf8)),
            .success(snapshot(revision: 3)),
            .success(snapshot(revision: 200_000_000, title: "Changed under the same revision")),
            .failure(URLError(.notConnectedToInternet))
        ]
        for result in failures {
            await store.refresh(using: StubCatalogTransport(result))
            XCTAssertEqual(store.catalog?.revision, 200_000_000)
            XCTAssertEqual(store.state.cooking, progress)
            XCTAssertEqual(store.state.selectedRecipe, recipe)
            XCTAssertEqual(store.state.favorites[recipe.id], recipe.title)
            XCTAssertEqual(store.state.contribution.title, "Local draft kept offline")
            XCTAssertEqual(try Data(contentsOf: cache), update)
            XCTAssertTrue(store.catalogStatus.contains("failed"))
        }
        let restored = WorkshopStore(storageDirectory: directory, bundledCatalogData: seed)
        XCTAssertEqual(restored.catalog, store.catalog)
        XCTAssertEqual(restored.state.cooking, progress)
    }

    @MainActor
    func testAutomaticRefreshIsThrottledAcrossRelaunchManualStillWorksAndFailureIsThrottled() async throws {
        let directory = try testDirectory()
        let seed = snapshot(revision: 2)
        let transport = StubCatalogTransport(.success(snapshot(revision: 3)))
        let now = Date(timeIntervalSince1970: 1_000_000)
        let store = WorkshopStore(storageDirectory: directory, bundledCatalogData: seed)
        await store.refreshAutomatically(at: now, using: transport)
        await store.refreshAutomatically(at: now.addingTimeInterval(60), using: transport)
        XCTAssertEqual(transport.calls, 1)
        await store.refresh(using: transport, at: now.addingTimeInterval(61))
        XCTAssertEqual(transport.calls, 2, "Manual refresh bypasses the automatic throttle")
        let restored = WorkshopStore(storageDirectory: directory, bundledCatalogData: seed)
        await restored.refreshAutomatically(at: now.addingTimeInterval(21_660), using: transport)
        XCTAssertEqual(transport.calls, 2, "The attempt time persists across relaunch")
        await restored.refreshAutomatically(at: now.addingTimeInterval(21_661), using: transport)
        XCTAssertEqual(transport.calls, 3)
        let failure = StubCatalogTransport(.failure(URLError(.notConnectedToInternet)))
        await restored.refreshAutomatically(at: now.addingTimeInterval(43_261), using: failure)
        await restored.refreshAutomatically(at: now.addingTimeInterval(43_262), using: failure)
        XCTAssertEqual(failure.calls, 1, "Failed attempts must not retry on every foreground")
    }

    @MainActor
    func testUntrustedLegacyAndEmptyApprovedCacheCannotReplaceSeed() throws {
        let directory = try testDirectory()
        try snapshot(revision: 999, title: "Legacy synthetic").write(to: directory.appendingPathComponent("catalog.json"))
        var store = WorkshopStore(storageDirectory: directory, bundledCatalogData: snapshot(revision: 2))
        XCTAssertEqual(store.catalog?.revision, 2)
        try Data(#"{"version":1,"revision":999,"recipes":[]}"#.utf8)
            .write(to: directory.appendingPathComponent("catalog.approved.json"))
        store = WorkshopStore(storageDirectory: directory, bundledCatalogData: snapshot(revision: 2))
        XCTAssertEqual(store.catalog?.revision, 2)
        XCTAssertEqual(store.catalog?.recipes.count, 1)
    }

#if DEBUG
    @MainActor
    func testLoopbackRevisionEqualToSeedIsIsolatedFromApprovedCacheAndThrottle() async throws {
        let directory = try testDirectory()
        let seed = snapshot(revision: 2)
        let store = WorkshopStore(storageDirectory: directory, bundledCatalogData: seed)
        store.state.localEndpoint = "http://127.0.0.1:18787"
        let local = snapshot(revision: 2, title: "Local synthetic only")
        await store.refresh(using: StubCatalogTransport(.success(local)))
        XCTAssertTrue(store.isLocalCatalog)
        XCTAssertNil(store.state.lastCatalogRefreshAttempt)
        XCTAssertEqual(try Data(contentsOf: directory.appendingPathComponent("catalog.local.json")), local)
        XCTAssertFalse(FileManager.default.fileExists(atPath: directory.appendingPathComponent("catalog.approved.json").path))
        store.state.localEndpoint = ""
        let restored = WorkshopStore(storageDirectory: directory, bundledCatalogData: seed)
        XCTAssertFalse(restored.isLocalCatalog)
        XCTAssertEqual(restored.catalog?.recipes.first?.title, "Test dish")
    }
#endif

    private func testDirectory() throws -> URL {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        addTeardownBlock { try FileManager.default.removeItem(at: directory) }
        return directory
    }

    private func snapshot(revision: Int, title: String = "Test dish") -> Data {
        Data("""
        {"version":1,"revision":\(revision),"recipes":[{"id":"test-dish","title":"\(title)","role":"main",
        "servings":"Test only","meals":["lunch"],"minutes":20,"ingredients":["Test only"],
        "steps":["Test one","Test two"],"diets":[]}]}
        """.utf8)
    }
}

@MainActor
private final class StubCatalogTransport: CatalogTransport {
    private let result: Result<Data, Error>
    private(set) var calls = 0

    init(_ result: Result<Data, Error>) { self.result = result }

    func fetch() async throws -> Data {
        calls += 1
        return try result.get()
    }
}
