import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

enum CatalogTransportError: Error {
    case invalidEndpoint, invalidResponse, tooLarge
}

struct LocalCatalogTransport: CatalogTransport {
    let endpoint: URL

    func fetch() async throws -> Data {
        guard let endpoint = LocalEndpoint.parse(endpoint.absoluteString) else {
            throw CatalogTransportError.invalidEndpoint
        }
        return try await downloadCatalog(from: endpoint.appendingPathComponent("catalog/v1/recipes.json"))
    }
}

struct ApprovedCatalogTransport: CatalogTransport {
    static let address = "https://recipeworkshop.in/catalog/v1/recipes.json"
    let url: URL

    init(url: URL = URL(string: address)!) { self.url = url }

    func fetch() async throws -> Data {
        guard url.absoluteString == Self.address else { throw CatalogTransportError.invalidEndpoint }
        return try await downloadCatalog(from: url)
    }
}

enum CatalogTransferPolicy {
    static let maximumBytes = 2_000_000
    static let timeout: TimeInterval = 10

    static func validate(_ response: URLResponse, expectedURL: URL) throws {
        guard let response = response as? HTTPURLResponse,
              response.statusCode == 200,
              response.url?.absoluteString == expectedURL.absoluteString else {
            throw CatalogTransportError.invalidResponse
        }
        guard response.expectedContentLength <= maximumBytes else { throw CatalogTransportError.tooLarge }
    }
}

struct CatalogDownloadBuffer {
    private(set) var data = Data()

    mutating func append(_ chunk: Data) throws {
        guard chunk.count <= CatalogTransferPolicy.maximumBytes - data.count else {
            throw CatalogTransportError.tooLarge
        }
        data.append(chunk)
    }
}

private func downloadCatalog(from url: URL) async throws -> Data {
    var request = URLRequest(url: url)
    request.httpMethod = "GET"
    request.timeoutInterval = CatalogTransferPolicy.timeout
    request.cachePolicy = .reloadIgnoringLocalCacheData
    request.httpShouldHandleCookies = false
    request.setValue("application/json", forHTTPHeaderField: "Accept")
    let delegate = BoundedCatalogDownload(expectedURL: url)
    let configuration = URLSessionConfiguration.ephemeral
    configuration.httpCookieStorage = nil
    configuration.httpShouldSetCookies = false
    configuration.urlCredentialStorage = nil
    configuration.urlCache = nil
    configuration.timeoutIntervalForRequest = CatalogTransferPolicy.timeout
    configuration.timeoutIntervalForResource = CatalogTransferPolicy.timeout
    let session = URLSession(configuration: configuration, delegate: delegate, delegateQueue: nil)
    defer { session.invalidateAndCancel() }
    return try await withTaskCancellationHandler {
        try await delegate.download(request, session: session)
    } onCancel: {
        session.invalidateAndCancel()
    }
}

// Streaming bounds memory for HTTPS and the explicitly selected loopback service.
final class BoundedCatalogDownload: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    private let lock = NSLock()
    private var continuation: CheckedContinuation<Data, Error>?
    private var buffer = CatalogDownloadBuffer()
    private var failure: Error?
    private let expectedURL: URL

    init(expectedURL: URL) { self.expectedURL = expectedURL }

    func download(_ request: URLRequest, session: URLSession) async throws -> Data {
        try await withCheckedThrowingContinuation { continuation in
            lock.lock()
            self.continuation = continuation
            lock.unlock()
            session.dataTask(with: request).resume()
        }
    }

    func urlSession(
        _ session: URLSession,
        dataTask: URLSessionDataTask,
        didReceive response: URLResponse,
        completionHandler: @escaping (URLSession.ResponseDisposition) -> Void
    ) {
        do {
            try CatalogTransferPolicy.validate(response, expectedURL: expectedURL)
            completionHandler(.allow)
        } catch {
            failure = error
            completionHandler(.cancel)
        }
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        do {
            try buffer.append(data)
        } catch {
            failure = error
            dataTask.cancel()
        }
    }

    func urlSession(
        _ session: URLSession,
        task: URLSessionTask,
        willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest,
        completionHandler: @escaping (URLRequest?) -> Void
    ) {
        failure = CatalogTransportError.invalidResponse
        completionHandler(nil)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        lock.lock()
        let continuation = self.continuation
        self.continuation = nil
        lock.unlock()
        if let error = failure ?? error {
            continuation?.resume(throwing: error)
        } else {
            continuation?.resume(returning: buffer.data)
        }
    }
}
