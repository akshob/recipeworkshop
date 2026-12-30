package org.recipeworkshop.android

import kotlinx.coroutines.runBlocking
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.jsonObject
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.Call
import okhttp3.Request
import org.junit.Assert.*
import org.junit.Test
import java.net.InetAddress
import java.util.concurrent.TimeUnit

class TransportTest {
    private fun approvedTransport(base: String, requests: MutableList<Request> = mutableListOf()): ApprovedCatalogTransport {
        val client = ApprovedCatalogTransport.catalogHttpClient()
        return ApprovedCatalogTransport(object : Call.Factory {
            override fun newCall(request: Request): Call {
                requests += request
                // Rewrite only inside this host-test seam. Production exposes no URL override.
                return client.newCall(request.newBuilder().url("$base/catalog/v1/recipes.json").build())
            }
        })
    }

    private suspend fun server(block: suspend (MockWebServer, String) -> Unit) {
        val server = MockWebServer()
        server.start(InetAddress.getByName("localhost"), 0)
        try { block(server, "http://localhost:${server.port}") } finally { server.shutdown() }
    }

    @Test fun endpointRejectsNonlocalHostsAndAmbiguousUrls() {
        val bad = listOf(
            "https://example.com/v1/submissions", "http://127.0.0.1/v1/submissions",
            "http://10.0.2.3/v1/submissions", "http://localhost.evil/v1/submissions",
            "http://localhost@evil.example/v1/submissions", "http://user@localhost/v1/submissions",
            "http://localhost/v1/submissions?x=y", "http://localhost/v1/submissions#x",
            "file:///v1/submissions", "http://localhost:0/v1/submissions", "http://localhost/wrong",
        )
        bad.forEach { url -> assertThrows(url, IllegalArgumentException::class.java) { LocalEndpoint.validate(url, "/v1/submissions") } }
        assertEquals("10.0.2.2", LocalEndpoint.validate("http://10.0.2.2:18787/v1/submissions", "/v1/submissions").host)
        assertEquals("http://localhost:18787/v1/events", LocalEndpoint.sibling("http://localhost:18787/v1/submissions", "/v1/events"))
    }

    @Test fun submissionUsesContractAndMatchingReceipt() = runBlocking {
        server { server, base ->
            val draft = fixtureDraft()
            server.enqueue(MockResponse().setBody("""{"id":"${draft.id}"}"""))
            val receipt = LoopbackSubmissionTransport("$base/v1/submissions").send(draft.request())
            assertEquals(Receipt(draft.id), receipt)
            val received = server.takeRequest(1, TimeUnit.SECONDS)!!
            assertEquals("POST", received.method)
            assertEquals("/v1/submissions", received.path)
            assertEquals(draft.request(), localJson.decodeFromString<SubmissionRequest>(received.body.readUtf8()))
        }
    }

    @Test fun redirectsAndAcceptedWithoutReceiptAreNotSuccess() = runBlocking {
        server { server, base ->
            val draft = fixtureDraft()
            for (code in listOf(302, 202, 500)) {
                server.enqueue(MockResponse().setResponseCode(code).setHeader("Location", "$base/redirected").setBody("""{"id":"${draft.id}"}"""))
                try {
                    LoopbackSubmissionTransport("$base/v1/submissions").send(draft.request())
                    fail("Expected status $code to fail")
                } catch (_: IllegalStateException) { }
            }
            assertEquals(3, server.requestCount)
            repeat(3) { assertEquals("/v1/submissions", server.takeRequest(1, TimeUnit.SECONDS)!!.path) }
        }
    }

    @Test fun malformedMismatchedAndOversizedReceiptsAreRejected() = runBlocking {
        server { server, base ->
            for (body in listOf("not json", """{"id":"wrong"}""", """{"id":"${"x".repeat(17_000)}"}""")) {
                server.enqueue(MockResponse().setBody(body))
                try {
                    LoopbackSubmissionTransport("$base/v1/submissions").send(fixtureDraft().request())
                    fail("Expected invalid receipt")
                } catch (_: Exception) { }
            }
        }
    }

    @Test fun catalogDownloadUsesGetAndFullSnapshotParser() = runBlocking {
        server { server, base ->
            server.enqueue(MockResponse().setBody(fixtureCatalog(revision = 2)))
            val raw = LoopbackCatalogTransport("$base/catalog/v1/recipes.json").fetch()
            assertTrue(Catalog.read(raw).valid)
            assertEquals(2, Catalog.read(raw).revision)
            assertEquals("GET", server.takeRequest(1, TimeUnit.SECONDS)!!.method)
        }
    }

    @Test fun approvedCatalogIsFixedAnonymousGetAndClientIsBoundedWithoutRedirectsOrRetries() = runBlocking {
        val client = ApprovedCatalogTransport.catalogHttpClient()
        assertFalse(client.followRedirects)
        assertFalse(client.followSslRedirects)
        assertFalse(client.retryOnConnectionFailure)
        assertEquals(5_000, client.connectTimeoutMillis)
        assertEquals(10_000, client.readTimeoutMillis)
        assertEquals(15_000, client.callTimeoutMillis)
        server { server, base ->
            val sent = mutableListOf<Request>()
            val raw = fixtureCatalog(revision = 220_000_000)
            server.enqueue(MockResponse().setBody(raw))
            assertEquals(raw, approvedTransport(base, sent).fetch())
            assertEquals(1, sent.size)
            assertEquals("https://recipeworkshop.in/catalog/v1/recipes.json", sent.single().url.toString())
            assertEquals(setOf("Accept"), sent.single().headers.names())
            assertNull(sent.single().body)
            assertEquals("GET", sent.single().method)
            val received = server.takeRequest(1, TimeUnit.SECONDS)!!
            assertEquals("/catalog/v1/recipes.json", received.path)
            assertEquals("GET", received.method)
            assertNull(received.getHeader("Authorization"))
            assertNull(received.getHeader("Cookie"))
        }
    }

    @Test fun approvedCatalogRejectsRedirectsAndUnsuccessfulStatusesWithoutFollowingOrRetrying() = runBlocking {
        server { server, base ->
            val transport = approvedTransport(base)
            val statuses = listOf(301, 302, 307, 308, 304, 408, 500, 503)
            for (status in statuses) {
                server.enqueue(MockResponse().setResponseCode(status).setHeader("Location", "$base/never-follow").setHeader("Retry-After", "0"))
                try { transport.fetch(); fail("Expected $status to fail") } catch (_: IllegalStateException) { }
            }
            assertEquals(statuses.size, server.requestCount)
            repeat(statuses.size) { assertEquals("/catalog/v1/recipes.json", server.takeRequest(1, TimeUnit.SECONDS)!!.path) }
        }
    }

    @Test fun approvedCatalogHonorsExactLimitForKnownAndChunkedBodies() = runBlocking {
        server { server, base ->
            assertEquals(2_000_000, ApprovedCatalogTransport.MAX_BYTES)
            val seed = fixtureCatalog()
            val atLimit = seed + " ".repeat(ApprovedCatalogTransport.MAX_BYTES - seed.utf8Size())
            server.enqueue(MockResponse().setBody(atLimit))
            server.enqueue(MockResponse().setChunkedBody(atLimit, 8_192))
            repeat(2) { assertEquals(atLimit, approvedTransport(base).fetch()) }
            val oversized = "x".repeat(ApprovedCatalogTransport.MAX_BYTES + 1)
            server.enqueue(MockResponse().setBody(oversized))
            server.enqueue(MockResponse().setChunkedBody(oversized, 8_192))
            repeat(2) {
                try { approvedTransport(base).fetch(); fail("Expected size rejection") } catch (_: IllegalStateException) { }
            }
            assertEquals(4, server.requestCount)
        }
    }

    @Test fun eventsAreOptInAllowlistedIdentifierFreeAndAccept204() = runBlocking {
        server { server, base ->
            var optedIn = false
            val client = TelemetryClient({ optedIn }, LoopbackEventTransport("$base/v1/events"))
            assertFalse(client.send("recipe_open", "success"))
            optedIn = true
            assertFalse(client.send("recipe_open", "fixture-recipe-id"))
            assertFalse(client.send("free_text", "contact@example.com"))
            assertEquals(0, server.requestCount)
            server.enqueue(MockResponse().setResponseCode(204))
            assertTrue(client.send("recipe_open", "success"))
            optedIn = false
            assertFalse(client.send("submission", "failure"))
            assertEquals(1, server.requestCount)
            val received = server.takeRequest(1, TimeUnit.SECONDS)!!.body.readUtf8()
            val event = localJson.decodeFromString<EventEnvelope>(received).events.single()
            assertEquals(ClientEvent.allowlisted("recipe_open", "success"), event)
            assertEquals("android", event.platform)
            assertEquals(setOf("events"), localJson.parseToJsonElement(received).jsonObject.keys)
            assertFalse(received.contains("\"id\""))
        }
    }
}
