package org.recipeworkshop.android

import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Assume.assumeNotNull
import org.junit.Test

/** Explicit opt-in integration test; never starts a service or uses a nonlocal destination. */
class LocalWorkerTest {
    @Test fun configuredLocalWorkerContract() = runBlocking {
        val url = System.getProperty("recipeworkshop.localWorker")
        assumeNotNull(url)
        val submissionUrl = url!!
        LocalEndpoint.validate(submissionUrl, "/v1/submissions")
        val catalog = Catalog.read(
            LoopbackCatalogTransport(LocalEndpoint.sibling(submissionUrl, "/catalog/v1/recipes.json")).fetch(),
        )
        assertTrue(catalog.valid)
        assertTrue(catalog.revision >= 2)
        val draft = Draft(
            title = "Synthetic Android contract fixture", ingredients = "Synthetic test ingredients",
            steps = "Synthetic test instructions", permission = true,
        )
        val transport = LoopbackSubmissionTransport(submissionUrl)
        var stored = AppState(draft = draft)
        val receipt = submitDurably(
            draft, transport,
            saveDraft = { stored = AppState.decode(stored.encoded()) },
            saveReceipt = { stored = AppState.decode(stored.copy(receipt = it).encoded()) },
        )
        assertEquals(draft.id, receipt.id)
        assertEquals(receipt, stored.receipt)
        assertEquals(receipt, transport.send(draft.request()))
        val client = TelemetryClient(
            { true },
            LoopbackEventTransport(LocalEndpoint.sibling(submissionUrl, "/v1/events")),
        )
        assertTrue(client.send("submission", "success"))
    }
}
