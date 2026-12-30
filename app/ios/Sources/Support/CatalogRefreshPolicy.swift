import Foundation
import RecipeCore

enum CatalogUpdateError: Error {
    case olderRevision, changedRevision, emptySnapshot, storageUnavailable
}

enum CatalogRefreshPolicy {
    static let minimumAutomaticInterval: TimeInterval = 6 * 60 * 60

    static func isDue(lastAttempt: Date?, now: Date) -> Bool {
        guard let lastAttempt else { return true }
        return now < lastAttempt || now.timeIntervalSince(lastAttempt) >= minimumAutomaticInterval
    }

    static func validatedUpdate(_ data: Data, replacing current: Catalog?) throws -> Catalog {
        let updated = try Catalog.load(data)
        guard !updated.recipes.isEmpty else { throw CatalogUpdateError.emptySnapshot }
        if let current {
            guard updated.revision >= current.revision else { throw CatalogUpdateError.olderRevision }
            if updated.revision == current.revision, updated != current {
                throw CatalogUpdateError.changedRevision
            }
        }
        return updated
    }
}
