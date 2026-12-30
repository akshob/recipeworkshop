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
        var request = URLRequest(url: endpoint.appendingPathComponent("catalog/v1/recipes.json"))
        request.timeoutInterval = 10
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        let delegate = BoundedCatalogDownload()
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        let session = URLSession(configuration: configuration, delegate: delegate, delegateQueue: nil)
        defer { session.invalidateAndCancel() }
        return try await withTaskCancellationHandler {
            try await delegate.download(request, session: session)
        } onCancel: {
            session.invalidateAndCancel()
        }
    }
}

// Streaming prevents a misconfigured development server from filling memory.
private final class BoundedCatalogDownload: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    private let lock = NSLock()
    private var continuation: CheckedContinuation<Data, Error>?
    private var buffer = Data()
    private var failure: Error?
    private let maximumBytes = 2_000_000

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
        guard let response = response as? HTTPURLResponse,
              response.statusCode == 200,
              response.url?.host == "127.0.0.1" else {
            failure = CatalogTransportError.invalidResponse
            completionHandler(.cancel)
            return
        }
        guard response.expectedContentLength <= maximumBytes else {
            failure = CatalogTransportError.tooLarge
            completionHandler(.cancel)
            return
        }
        completionHandler(.allow)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard buffer.count + data.count <= maximumBytes else {
            failure = CatalogTransportError.tooLarge
            dataTask.cancel()
            return
        }
        buffer.append(data)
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
            continuation?.resume(returning: buffer)
        }
    }
}
