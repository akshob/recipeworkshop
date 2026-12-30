import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

public struct ContributionDraft: Codable, Equatable {
    public var id = UUID().uuidString.lowercased()
    public var title = ""
    public var ingredients = ""
    public var steps = ""
    public var contact = ""
    public var credit = ""
    public var permission = false

    public init() {}

    public var isValid: Bool {
        func valid(_ value: String, _ maximum: Int) -> Bool {
            !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
            value.utf8.count <= maximum
        }
        return permission && valid(title, 160) && valid(ingredients, 4000) &&
            valid(steps, 6000) && contact.utf8.count <= 254 && credit.utf8.count <= 160
    }
}

public struct SubmissionReceipt: Codable {
    public let id: String
}

public struct TelemetryEvent: Codable, Equatable {
    public let name: String
    public let value: String
    public let platform: String

    public init(name: String, value: String, platform: String) {
        self.name = name
        self.value = value
        self.platform = platform
    }
}

public struct LocalService {
    public enum ServiceError: LocalizedError {
        case notConfigured, invalidDraft, invalidReceipt, rejected(Int)

        public var errorDescription: String? {
            switch self {
            case .notConfigured: return "The local service isn't configured."
            case .invalidDraft: return "Check the recipe fields and permission before sending."
            case .invalidReceipt: return "The service did not confirm this submission."
            case .rejected(let status): return "The local service returned HTTP \(status)."
            }
        }
    }

    private let endpoint: URL

    public init(endpoint: URL) {
        self.endpoint = endpoint
    }

    public func submit(_ draft: ContributionDraft) async throws -> SubmissionReceipt {
        guard draft.isValid else { throw ServiceError.invalidDraft }
        let response = try await post(draft, to: "submissions", accepting: [200, 201])
        let receipt = try JSONDecoder().decode(SubmissionReceipt.self, from: response)
        guard receipt.id == draft.id else { throw ServiceError.invalidReceipt }
        return receipt
    }

    public func send(_ events: [TelemetryEvent]) async throws {
        struct Batch: Encodable { let events: [TelemetryEvent] }
        _ = try await post(Batch(events: events), to: "events", accepting: [204])
    }

    private func post<T: Encodable>(_ value: T, to route: String, accepting statuses: Set<Int>) async throws -> Data {
        guard endpoint.scheme == "http", endpoint.host == "127.0.0.1",
              endpoint.user == nil, endpoint.password == nil,
              endpoint.query == nil, endpoint.fragment == nil,
              endpoint.path.isEmpty || endpoint.path == "/",
              let port = endpoint.port, (1...65535).contains(port) else {
            throw ServiceError.notConfigured
        }
        var request = URLRequest(url: endpoint.appendingPathComponent("v1").appendingPathComponent(route))
        request.timeoutInterval = 8
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(value)
        let session = URLSession(configuration: .ephemeral, delegate: NoRedirects(), delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }
        let (data, response) = try await session.data(for: request)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard statuses.contains(status) else { throw ServiceError.rejected(status) }
        return data
    }
}

private final class NoRedirects: NSObject, URLSessionTaskDelegate, Sendable {
    func urlSession(
        _ session: URLSession,
        task: URLSessionTask,
        willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest,
        completionHandler: @escaping @Sendable (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}
