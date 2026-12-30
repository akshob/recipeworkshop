package org.recipeworkshop.android

import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException

class SubmissionTest {
    @Test fun acknowledgementFollowsBothDurableWrites() = runBlocking {
        val draft = fixtureDraft()
        val order = mutableListOf<String>()
        val transport = object : SubmissionTransport {
            override suspend fun send(request: SubmissionRequest): Receipt {
                order += "send"
                assertEquals(draft.id, request.id)
                assertTrue(request.permission)
                return Receipt(request.id)
            }
        }
        val receipt = submitDurably(draft, transport, { order += "draft" }, { order += "receipt" })
        assertEquals(draft.id, receipt.id)
        assertEquals(listOf("draft", "send", "receipt"), order)
    }

    @Test fun failedSendRetainsDraftAndStableRetryId() = runBlocking {
        val draft = fixtureDraft()
        val requests = mutableListOf<SubmissionRequest>()
        var savedDraft = ""
        var savedReceipt: Receipt? = null
        val transport = object : SubmissionTransport {
            override suspend fun send(request: SubmissionRequest): Receipt {
                requests += request
                throw IOException("Synthetic failure")
            }
        }
        repeat(2) {
            try {
                submitDurably(draft, transport, { savedDraft = AppState(draft = draft).encoded() }, { savedReceipt = it })
                fail("Expected failure")
            } catch (_: IOException) { }
        }
        assertEquals(draft, AppState.decode(savedDraft).draft)
        assertNull(savedReceipt)
        assertEquals(listOf(draft.id, draft.id), requests.map { it.id })
    }

    @Test fun storageFailureOrMismatchedReceiptCannotAcknowledge() = runBlocking {
        val draft = fixtureDraft()
        var sent = 0
        var acknowledged = false
        val transport = object : SubmissionTransport {
            override suspend fun send(request: SubmissionRequest): Receipt {
                sent++
                return Receipt(request.id)
            }
        }
        try {
            submitDurably(draft, transport, { throw IOException("Disk full") }, { acknowledged = true })
            fail("Expected save failure")
        } catch (_: IOException) { }
        assertEquals(0, sent)
        try {
            submitDurably(draft, transport, {}, { throw IOException("Disk full") })
            acknowledged = true
        } catch (_: IOException) { }
        assertFalse(acknowledged)
        val wrong = object : SubmissionTransport {
            override suspend fun send(request: SubmissionRequest) = Receipt("not-the-request")
        }
        try {
            submitDurably(draft, wrong, {}, { acknowledged = true })
            fail("Expected mismatched receipt failure")
        } catch (_: IllegalArgumentException) { }
        assertFalse(acknowledged)
    }
}
