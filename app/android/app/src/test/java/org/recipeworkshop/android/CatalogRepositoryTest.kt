package org.recipeworkshop.android

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.io.IOException

private class MemoryCatalogStorage(
    var raw: String? = null,
    var attempt: Long? = null,
) : CatalogStorage {
    var failWrite = false
    var failAttempt = false
    var writes = 0
    override fun loadCatalog(): String? = raw
    override fun saveCatalog(raw: String) {
        if (failWrite) throw IOException("Synthetic disk failure")
        this.raw = raw
        writes++
    }
    override fun loadCatalogAttempt(): Long? = attempt
    override fun saveCatalogAttempt(timeMillis: Long) {
        if (failAttempt) throw IOException("Synthetic timestamp failure")
        attempt = timeMillis
    }
}

private fun transport(block: suspend () -> String) = object : CatalogTransport {
    override suspend fun fetch(): String = block()
}

class CatalogRepositoryTest {
    @Test fun generatedReleaseSeedIsValidNonemptyApprovedAndCredited() {
        val raw = File(checkNotNull(System.getProperty("recipeworkshop.releaseCatalog"))).readText()
        val catalog = Catalog.read(raw)
        assertTrue(catalog.notice, catalog.valid)
        assertTrue(catalog.revision >= 2)
        assertTrue(catalog.recipes.isNotEmpty())
        assertTrue(catalog.recipes.none { it.id.startsWith("demo-") })
        assertTrue(catalog.recipes.any { !it.credit.isNullOrBlank() })
        assertTrue(catalog.recipes.all { it.role in setOf("main", "pantry", "dish") })
    }

    @Test fun releaseAndDebugAccessCannotCrossOriginsOrAutoRefreshModes() {
        val release = catalogAccess(debug = false, "http://localhost:18787/v1/submissions")
        assertTrue(release.transport is ApprovedCatalogTransport)
        assertTrue(release.automatic)
        assertFalse(release.allowSynthetic)
        val debug = catalogAccess(debug = true, "")
        assertNull(debug.transport)
        assertFalse(debug.automatic)
        val local = catalogAccess(debug = true, "http://localhost:18787/v1/submissions")
        assertTrue(local.transport is LoopbackCatalogTransport)
        assertFalse(local.automatic)
        assertTrue(local.allowSynthetic)
        assertNull(catalogAccess(debug = true, ApprovedCatalogTransport.URL).transport)
    }

    @Test fun cacheSelectionKeepsSeedOnMalformedEmptyOlderOrSyntheticCache() {
        val bundle = Catalog.read(fixtureCatalog(revision = 2))
        val invalid = listOf(
            "not JSON", fixtureCatalog(emptyList(), 500), fixtureCatalog(revision = 1),
            fixtureCatalog(listOf(fixtureRecipe("demo-lemon-rice")), 999),
        )
        invalid.forEach { raw ->
            val repo = CatalogRepository(bundle, MemoryCatalogStorage(raw), CatalogAccess(null, false))
            assertEquals(bundle, repo.catalog.value)
        }
        val cache = fixtureCatalog(listOf(fixtureRecipe().copy(title = "Cached snapshot")), 300_000_000)
        assertEquals(
            Catalog.read(cache),
            CatalogRepository(bundle, MemoryCatalogStorage(cache), CatalogAccess(null, false)).catalog.value,
        )
    }

    @Test fun refreshDurablyAcceptsBuildTimeRevisionWithoutReplacingActiveSnapshot() = runBlocking {
        val old = fixtureRecipe().copy(credit = "Original credit")
        val current = fixtureCatalog(listOf(old), 2)
        val incoming = fixtureCatalog(listOf(old.copy(title = "New catalog title", credit = "Updated credit")), 220_000_000)
        val storage = MemoryCatalogStorage(current)
        val state = AppState(favorites = setOf(old.id), draft = fixtureDraft())
            .open(old).requestCooking().copy(cookStep = 1, checked = setOf(0))
        val repo = CatalogRepository(Catalog.read(current), storage, CatalogAccess(transport { incoming }, true)) { 100 }
        assertEquals(CatalogRefreshResult.UPDATED, repo.refresh(automatic = true))
        assertEquals(incoming, storage.raw)
        assertEquals(1, storage.writes)
        assertEquals(220_000_000, repo.catalog.value.revision)
        val restored = AppState.decode(state.encoded()).open(repo.catalog.value.recipes.single())
        assertEquals(old, restored.activeCookingRecipe)
        assertEquals(old, restored.recipe)
        assertEquals(setOf(0), restored.checked)
        assertEquals(1, restored.cookStep)
        assertEquals(state.favorites, restored.favorites)
        assertEquals(state.draft, restored.draft)
    }

    @Test fun malformedEmptySyntheticAndStorageFailuresNeverReplaceCurrentCatalog() = runBlocking {
        val original = fixtureCatalog(revision = 2)
        val bad = listOf(
            "not JSON", fixtureCatalog(emptyList(), 200), fixtureCatalog(listOf(fixtureRecipe("demo-lemon-rice")), 200),
            fixtureCatalog(revision = 200).replace("\"credit\":null", "\"credit\":42"),
            fixtureCatalog(listOf(fixtureRecipe(), fixtureRecipe()), 200),
        )
        for (incoming in bad) {
            val storage = MemoryCatalogStorage(original)
            val repo = CatalogRepository(Catalog.read(original), storage, CatalogAccess(transport { incoming }, true))
            assertEquals(incoming, CatalogRefreshResult.FAILED, repo.refresh(automatic = false))
            assertEquals(original, storage.raw)
            assertEquals(Catalog.read(original), repo.catalog.value)
            assertFalse(repo.refreshing.value)
        }
        val storage = MemoryCatalogStorage(original).apply { failWrite = true }
        val repo = CatalogRepository(
            Catalog.read(original), storage, CatalogAccess(transport { fixtureCatalog(revision = 200) }, true),
        )
        assertEquals(CatalogRefreshResult.FAILED, repo.refresh(automatic = false))
        assertEquals(original, storage.raw)
        assertEquals(2, repo.catalog.value.revision)
    }

    @Test fun equalAndOlderRevisionsAreUnchangedEvenIfRecipeTextDiffers() = runBlocking {
        val original = fixtureCatalog(revision = 2)
        for (revision in listOf(1, 2)) {
            val storage = MemoryCatalogStorage(original)
            val repo = CatalogRepository(Catalog.read(original), storage, CatalogAccess(transport {
                fixtureCatalog(listOf(fixtureRecipe().copy(title = "Different title")), revision)
            }, true))
            assertEquals(CatalogRefreshResult.UNCHANGED, repo.refresh(automatic = false))
            assertEquals(original, storage.raw)
            assertEquals(0, storage.writes)
            assertEquals(Catalog.read(original), repo.catalog.value)
        }
    }

    @Test fun automaticAttemptsAreThrottledForSixHoursAcrossFailuresAndRelaunchButManualWorks() = runBlocking {
        var now = 1_000L
        var calls = 0
        val storage = MemoryCatalogStorage()
        val access = CatalogAccess(transport { calls++; throw IOException("Synthetic offline failure") }, true)
        val bundle = Catalog.read(fixtureCatalog(revision = 2))
        val repo = CatalogRepository(bundle, storage, access) { now }
        assertEquals(6 * 60 * 60 * 1_000L, CatalogRepository.AUTOMATIC_INTERVAL_MILLIS)
        assertEquals(CatalogRefreshResult.FAILED, repo.refresh(automatic = true))
        now++
        assertEquals(CatalogRefreshResult.THROTTLED, repo.refresh(automatic = true))
        val relaunched = CatalogRepository(bundle, storage, access) { now }
        assertEquals(CatalogRefreshResult.THROTTLED, relaunched.refresh(automatic = true))
        assertEquals(1, calls)
        assertEquals(CatalogRefreshResult.FAILED, relaunched.refresh(automatic = false))
        assertEquals(2, calls)
        now += CatalogRepository.AUTOMATIC_INTERVAL_MILLIS - 1
        assertEquals(CatalogRefreshResult.THROTTLED, relaunched.refresh(automatic = true))
        now++
        assertEquals(CatalogRefreshResult.FAILED, relaunched.refresh(automatic = true))
        assertEquals(3, calls)
    }

    @Test fun backwardsClockCannotDisableRefreshForeverAndTimestampFailurePreventsNetwork() = runBlocking {
        val storage = MemoryCatalogStorage(attempt = 10_000)
        var calls = 0
        val access = CatalogAccess(transport { calls++; fixtureCatalog(revision = 2) }, true)
        val repo = CatalogRepository(Catalog.read(fixtureCatalog()), storage, access) { 100 }
        assertEquals(CatalogRefreshResult.UPDATED, repo.refresh(automatic = true))
        assertEquals(100L, storage.attempt)
        storage.failAttempt = true
        assertEquals(CatalogRefreshResult.FAILED, repo.refresh(automatic = false))
        assertEquals(1, calls)
    }

    @Test fun automaticDebugIsDisabledWhileManualDemoRevisionRemainsIndependent() = runBlocking {
        var calls = 0
        val demo = fixtureCatalog(listOf(fixtureRecipe("demo-local")), 1)
        val access = CatalogAccess(transport { calls++; fixtureCatalog(listOf(fixtureRecipe("demo-local")), 2) }, false, true)
        val repo = CatalogRepository(Catalog.read(demo), MemoryCatalogStorage(), access)
        assertEquals(CatalogRefreshResult.DISABLED, repo.refresh(automatic = true))
        assertEquals(0, calls)
        assertEquals(CatalogRefreshResult.UPDATED, repo.refresh(automatic = false))
        assertEquals(2, repo.catalog.value.revision)
        assertEquals("demo-local", repo.catalog.value.recipes.single().id)
    }

    @Test fun overlappingForegroundAndManualRequestsCoalesceAndCancellationReleasesLock() = runBlocking {
        val entered = CompletableDeferred<Unit>()
        val release = CompletableDeferred<Unit>()
        var calls = 0
        val repo = CatalogRepository(Catalog.read(fixtureCatalog()), MemoryCatalogStorage(), CatalogAccess(transport {
            calls++
            entered.complete(Unit)
            release.await()
            fixtureCatalog(revision = 2)
        }, true))
        val first = async { repo.refresh(automatic = true) }
        entered.await()
        assertTrue(repo.refreshing.value)
        assertEquals(CatalogRefreshResult.IN_PROGRESS, repo.refresh(automatic = false))
        release.complete(Unit)
        assertEquals(CatalogRefreshResult.UPDATED, first.await())
        assertEquals(1, calls)
        assertFalse(repo.refreshing.value)
        var cancel = true
        val cancelled = CatalogRepository(Catalog.read(fixtureCatalog()), MemoryCatalogStorage(), CatalogAccess(transport {
            if (cancel) throw CancellationException("Synthetic cancellation")
            fixtureCatalog(revision = 2)
        }, true))
        try { cancelled.refresh(automatic = false); fail("Expected cancellation") } catch (_: CancellationException) { }
        assertFalse(cancelled.refreshing.value)
        cancel = false
        assertEquals(CatalogRefreshResult.UPDATED, cancelled.refresh(automatic = false))
    }
}
