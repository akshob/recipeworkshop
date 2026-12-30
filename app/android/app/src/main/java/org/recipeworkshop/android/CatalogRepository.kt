package org.recipeworkshop.android

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.withContext

interface CatalogStorage {
    fun loadCatalog(): String?
    fun saveCatalog(raw: String)
    fun loadCatalogAttempt(): Long?
    fun saveCatalogAttempt(timeMillis: Long)
}

enum class CatalogRefreshResult { UPDATED, UNCHANGED, FAILED, THROTTLED, DISABLED, IN_PROGRESS }

data class CatalogAccess(val transport: CatalogTransport?, val automatic: Boolean, val allowSynthetic: Boolean = false)

/** Release cannot inherit a Debug loopback override; Debug cannot contact the live feed. */
fun catalogAccess(debug: Boolean, localSubmissionUrl: String): CatalogAccess = if (!debug) {
    CatalogAccess(ApprovedCatalogTransport(), automatic = true)
} else {
    CatalogAccess(
        localSubmissionUrl.takeIf(String::isNotBlank)?.let {
            runCatching { LoopbackCatalogTransport(LocalEndpoint.sibling(it, "/catalog/v1/recipes.json")) }.getOrNull()
        },
        automatic = false,
        allowSynthetic = true,
    )
}

/** Catalog-only state: never rewrites navigation, favorites, drafts or cooking snapshots. */
class CatalogRepository(
    bundled: Catalog,
    private val storage: CatalogStorage,
    private val access: CatalogAccess,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    companion object { const val AUTOMATIC_INTERVAL_MILLIS = 6 * 60 * 60 * 1_000L }

    private val lock = Mutex()
    private var lastAttempt = runCatching { storage.loadCatalogAttempt() }.getOrNull()
    private fun acceptable(catalog: Catalog): Boolean = catalog.valid && catalog.recipes.isNotEmpty() &&
        (access.allowSynthetic || catalog.recipes.none { it.id.startsWith("demo-", ignoreCase = true) })
    private val mutableCatalog = MutableStateFlow(
        runCatching { storage.loadCatalog()?.let(Catalog::read) }.getOrNull()
            ?.takeIf { acceptable(it) && it.revision >= bundled.revision } ?: bundled,
    )
    val catalog = mutableCatalog.asStateFlow()
    private val mutableRefreshing = MutableStateFlow(false)
    val refreshing = mutableRefreshing.asStateFlow()
    val canRefresh: Boolean get() = access.transport != null

    suspend fun refresh(automatic: Boolean): CatalogRefreshResult {
        val transport = access.transport ?: return CatalogRefreshResult.DISABLED
        if (automatic && !access.automatic) return CatalogRefreshResult.DISABLED
        if (!lock.tryLock()) return CatalogRefreshResult.IN_PROGRESS
        try {
            val now = clock()
            val previous = lastAttempt
            // A backwards wall clock must not suppress refresh forever.
            if (automatic && previous != null && now >= previous && now - previous < AUTOMATIC_INTERVAL_MILLIS) {
                return CatalogRefreshResult.THROTTLED
            }
            mutableRefreshing.value = true
            lastAttempt = now
            // Persist attempts (including failures) before networking to bound rapid relaunches.
            withContext(Dispatchers.IO) { storage.saveCatalogAttempt(now) }
            val raw = transport.fetch()
            val downloaded = Catalog.read(raw)
            require(acceptable(downloaded)) { "Invalid, empty or disallowed catalog snapshot." }
            if (downloaded.revision <= mutableCatalog.value.revision) return CatalogRefreshResult.UNCHANGED
            withContext(Dispatchers.IO) { storage.saveCatalog(raw) }
            mutableCatalog.value = downloaded
            return CatalogRefreshResult.UPDATED
        } catch (error: CancellationException) {
            throw error
        } catch (_: Exception) {
            return CatalogRefreshResult.FAILED
        } finally {
            mutableRefreshing.value = false
            lock.unlock()
        }
    }
}
