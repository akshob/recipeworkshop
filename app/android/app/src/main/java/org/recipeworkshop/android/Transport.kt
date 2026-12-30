package org.recipeworkshop.android

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import java.io.ByteArrayOutputStream
import java.net.HttpURLConnection
import java.net.URI
import java.util.concurrent.TimeUnit
import okhttp3.Call
import okhttp3.OkHttpClient
import okhttp3.Request

interface SubmissionTransport {
    suspend fun send(request: SubmissionRequest): Receipt
}

/** Local development only: emulator host or localhost; redirects are never followed. */
object LocalEndpoint {
    fun validate(value: String, path: String): URI {
        val uri = URI(value)
        require(uri.scheme == "http" || uri.scheme == "https") { "Use an HTTP loopback URL." }
        require(uri.host in setOf("localhost", "10.0.2.2")) { "Only localhost or the emulator host is allowed." }
        require(uri.rawUserInfo == null && uri.rawQuery == null && uri.rawFragment == null)
        require(uri.path == path) { "Unexpected service path." }
        require(uri.port == -1 || uri.port in 1..65535)
        return uri
    }

    fun sibling(submissionUrl: String, path: String): String {
        val source = validate(submissionUrl, "/v1/submissions")
        require(path in setOf("/v1/events", "/catalog/v1/recipes.json"))
        return URI(source.scheme, null, source.host, source.port, path, null, null).toASCIIString()
    }
}

class LoopbackSubmissionTransport(url: String) : SubmissionTransport {
    private val endpoint = LocalEndpoint.validate(url, "/v1/submissions")

    override suspend fun send(request: SubmissionRequest): Receipt = withContext(Dispatchers.IO) {
        val response = exchange(endpoint, "POST", localJson.encodeToString(request), setOf(200, 201), 16_384)
        val receipt = localJson.decodeFromString<Receipt>(response)
        require(receipt.id == request.id) { "Missing matching durable receipt." }
        receipt
    }
}

interface CatalogTransport {
    suspend fun fetch(): String
}

/** The only live endpoint: a fixed, anonymous, read-only approved catalog. */
class ApprovedCatalogTransport internal constructor(
    private val calls: Call.Factory = catalogHttpClient(),
) : CatalogTransport {
    companion object {
        const val URL = "https://recipeworkshop.in/catalog/v1/recipes.json"
        const val MAX_BYTES = 2_000_000

        internal fun catalogHttpClient(): OkHttpClient = OkHttpClient.Builder()
            .followRedirects(false)
            .followSslRedirects(false)
            .retryOnConnectionFailure(false)
            .connectTimeout(5, TimeUnit.SECONDS)
            .readTimeout(10, TimeUnit.SECONDS)
            .callTimeout(15, TimeUnit.SECONDS)
            .addNetworkInterceptor { chain ->
                val response = chain.proceed(chain.request())
                // Reject before OkHttp can perform status-driven follow-ups
                // (for example 503 + Retry-After: 0), not just redirects.
                if (response.code != 200) {
                    response.close()
                    error("Catalog request was not accepted.")
                }
                response
            }
            .build()
    }

    override suspend fun fetch(): String = withContext(Dispatchers.IO) {
        val request = Request.Builder().url(URL).get().header("Accept", "application/json").build()
        calls.newCall(request).execute().use { response ->
            check(response.code == 200) { "Catalog request was not accepted." }
            val body = checkNotNull(response.body) { "Catalog response is missing." }
            check(body.contentLength() <= MAX_BYTES) { "Catalog response is too large." }
            val bytes = ByteArrayOutputStream()
            body.byteStream().use { input ->
                val chunk = ByteArray(8_192)
                while (true) {
                    val count = input.read(chunk)
                    if (count < 0) break
                    check(bytes.size() + count <= MAX_BYTES) { "Catalog response is too large." }
                    bytes.write(chunk, 0, count)
                }
            }
            bytes.toString(Charsets.UTF_8.name())
        }
    }
}

class LoopbackCatalogTransport(url: String) : CatalogTransport {
    private val endpoint = LocalEndpoint.validate(url, "/catalog/v1/recipes.json")
    override suspend fun fetch(): String = withContext(Dispatchers.IO) {
        exchange(endpoint, "GET", null, setOf(200), 1_048_576)
    }
}

private fun exchange(endpoint: URI, method: String, body: String?, accepted: Set<Int>, limit: Int): String {
    val connection = endpoint.toURL().openConnection() as HttpURLConnection
    try {
        connection.requestMethod = method
        connection.instanceFollowRedirects = false
        connection.connectTimeout = 5_000
        connection.readTimeout = 10_000
        connection.setRequestProperty("Accept", "application/json")
        if (body != null) {
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
            connection.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
        }
        // 202 is not a durable acknowledgement. Redirects are never followed.
        check(connection.responseCode in accepted) { "The local service did not acknowledge the request." }
        if (connection.responseCode == 204) return ""
        val bytes = ByteArrayOutputStream()
        connection.inputStream.use { input ->
            val chunk = ByteArray(8_192)
            while (true) {
                val count = input.read(chunk)
                if (count < 0) break
                check(bytes.size() + count <= limit) { "Local response is too large." }
                bytes.write(chunk, 0, count)
            }
        }
        return bytes.toString(Charsets.UTF_8.name())
    } finally {
        connection.disconnect()
    }
}

@Serializable
@ConsistentCopyVisibility
data class ClientEvent private constructor(val name: String, val value: String, val platform: String = "android") {
    companion object {
        private val allowed = mapOf(
            "catalog_refresh" to setOf("success", "unchanged", "failure"),
            "filter_matches" to setOf("zero", "one", "two", "three_plus"),
            "recipe_open" to setOf("success"),
            "cooking_start" to setOf("success"),
            "cooking_finish" to setOf("success"),
            "submission" to setOf("success", "failure"),
        )

        fun allowlisted(name: String, value: String): ClientEvent? =
            if (value in allowed[name].orEmpty()) ClientEvent(name, value) else null
    }
}

@Serializable
data class EventEnvelope(val events: List<ClientEvent>)

fun interface EventTransport {
    suspend fun send(payload: EventEnvelope)
}

/** No identifiers, free text, retry queue, or production destination. */
class TelemetryClient(private val optedIn: () -> Boolean, private val transport: EventTransport) {
    suspend fun send(name: String, value: String): Boolean {
        if (!optedIn()) return false
        val event = ClientEvent.allowlisted(name, value) ?: return false
        transport.send(EventEnvelope(listOf(event)))
        return true
    }
}

class LoopbackEventTransport(url: String) : EventTransport {
    private val endpoint = LocalEndpoint.validate(url, "/v1/events")

    override suspend fun send(payload: EventEnvelope) {
        // Revalidate public data classes at the boundary, including deserialized/copy-created values.
        require(payload.events.size in 1..20)
        require(payload.events.all {
            it.platform == "android" && ClientEvent.allowlisted(it.name, it.value) == it
        })
        withContext(Dispatchers.IO) {
            exchange(endpoint, "POST", localJson.encodeToString(payload), setOf(200, 201, 204), 16_384)
        }
    }
}

fun transitionEvents(before: AppState, after: AppState, catalog: Catalog): List<Pair<String, String>> = buildList {
    if (after.filters != before.filters) {
        val count = catalog.recipes.count(after.filters::matches)
        add("filter_matches" to when (count) { 0 -> "zero"; 1 -> "one"; 2 -> "two"; else -> "three_plus" })
    }
    if (before.screen == Screen.HOME && after.screen == Screen.RECIPE && after.recipe != null) add("recipe_open" to "success")
    if (before.screen != Screen.COOK && after.screen == Screen.COOK) add("cooking_start" to "success")
    if (!before.cookingFinished && after.cookingFinished) add("cooking_finish" to "success")
}
