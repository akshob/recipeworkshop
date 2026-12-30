package org.recipeworkshop.android

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext

interface StateStorage {
    fun load(): AppState
    fun save(state: AppState)
}

class PreferenceStorage(application: Application) : StateStorage, CatalogStorage {
    private val preferences = application.getSharedPreferences("workshop-local-v1", 0)
    override fun load(): AppState = AppState.decode(preferences.getString("state", null))
    override fun save(state: AppState) {
        check(preferences.edit().putString("state", state.encoded()).commit()) { "Local storage failed." }
    }
    override fun loadCatalog(): String? = preferences.getString("catalog", null)
    override fun saveCatalog(raw: String) {
        check(preferences.edit().putString("catalog", raw).commit()) { "Catalog storage failed." }
    }
    override fun loadCatalogAttempt(): Long? =
        if (preferences.contains("catalog-attempt")) preferences.getLong("catalog-attempt", 0) else null
    override fun saveCatalogAttempt(timeMillis: Long) {
        check(preferences.edit().putLong("catalog-attempt", timeMillis).commit()) { "Catalog timestamp storage failed." }
    }
}

/** The receipt is returned only after the caller has durably saved it. */
suspend fun submitDurably(
    draft: Draft,
    transport: SubmissionTransport,
    saveDraft: suspend () -> Unit,
    saveReceipt: suspend (Receipt) -> Unit,
): Receipt {
    val request = draft.request()
    saveDraft()
    val receipt = transport.send(request)
    require(receipt.id == draft.id) { "No matching durable receipt." }
    saveReceipt(receipt)
    return receipt
}

class WorkshopViewModel(application: Application) : AndroidViewModel(application) {
    private val storage = PreferenceStorage(application)
    private val persistenceLock = Mutex()
    private val mutableState = MutableStateFlow(storage.load())
    val state = mutableState.asStateFlow()
    private val mutableMessage = MutableStateFlow<String?>(null)
    val message = mutableMessage.asStateFlow()
    private val mutableSending = MutableStateFlow(false)
    val sending = mutableSending.asStateFlow()
    private val bundledCatalog: Catalog = runCatching {
        application.assets.open("catalog.json").bufferedReader().use { Catalog.read(it.readText()) }
    }.getOrElse { Catalog(emptyList(), "The local catalog is unavailable.", valid = false) }
    private val catalogRepository = CatalogRepository(
        bundledCatalog, storage, catalogAccess(BuildConfig.DEBUG, BuildConfig.LOCAL_SUBMISSION_URL),
    )
    val catalog = catalogRepository.catalog
    val refreshing = catalogRepository.refreshing
    private val submissionTransport: SubmissionTransport? =
        BuildConfig.LOCAL_SUBMISSION_URL.takeIf(String::isNotBlank)?.let {
            runCatching { LoopbackSubmissionTransport(it) }.getOrNull()
        }
    val canSend: Boolean = submissionTransport != null
    val canRefresh: Boolean = catalogRepository.canRefresh
    private val telemetry: TelemetryClient? = BuildConfig.LOCAL_SUBMISSION_URL.takeIf(String::isNotBlank)?.let {
        runCatching {
            TelemetryClient(
                { mutableState.value.telemetryOptIn },
                LoopbackEventTransport(LocalEndpoint.sibling(it, "/v1/events")),
            )
        }.getOrNull()
    }

    fun change(transform: (AppState) -> AppState) {
        val before = mutableState.value
        mutableState.update(transform)
        transitionEvents(before, mutableState.value, catalog.value).forEach { (name, value) -> emit(name, value) }
        viewModelScope.launch {
            try {
                persist()
            } catch (error: CancellationException) {
                throw error
            } catch (_: Exception) {
                mutableMessage.value = "Could not save on this device. Keep the app open and try again."
            }
        }
    }

    private fun emit(name: String, value: String) {
        if (!mutableState.value.telemetryOptIn) return
        viewModelScope.launch {
            try {
                telemetry?.send(name, value)
            } catch (error: CancellationException) {
                throw error
            } catch (_: Exception) {
                // Deliberately drop local test events; never retain or retry them.
            }
        }
    }

    fun refreshCatalog() = requestCatalogRefresh(automatic = false)
    fun refreshCatalogOnForeground() = requestCatalogRefresh(automatic = true)

    private fun requestCatalogRefresh(automatic: Boolean) {
        viewModelScope.launch {
            when (catalogRepository.refresh(automatic)) {
                CatalogRefreshResult.UPDATED -> if (!automatic) {
                    mutableMessage.value = "Catalog saved for offline use. Cooking progress is unchanged."
                    emit("catalog_refresh", "success")
                }
                CatalogRefreshResult.UNCHANGED -> if (!automatic) {
                    mutableMessage.value = "Your catalog is up to date."
                    emit("catalog_refresh", "unchanged")
                }
                CatalogRefreshResult.FAILED -> if (!automatic) {
                    mutableMessage.value = "Refresh failed. Your previous catalog and cooking progress are unchanged."
                    emit("catalog_refresh", "failure")
                }
                else -> Unit
            }
        }
    }

    private suspend fun persist(transform: (AppState) -> AppState = { it }) {
        persistenceLock.withLock {
            val next = transform(mutableState.value)
            withContext(Dispatchers.IO) { storage.save(next) }
            mutableState.update(transform)
        }
    }

    fun toggleFavorite(recipe: Recipe) = change {
        it.copy(favorites = if (recipe.id in it.favorites) it.favorites - recipe.id else it.favorites + recipe.id)
    }

    fun updateDraft(transform: (Draft) -> Draft) {
        if (mutableSending.value || mutableState.value.receipt != null) return
        change { it.copy(draft = transform(it.draft)) }
    }

    fun sendDraft() {
        if (mutableSending.value || mutableState.value.receipt != null) return
        val draft = mutableState.value.draft
        val error = draft.validationError()
        if (error != null) {
            mutableMessage.value = error
            return
        }
        val transport = submissionTransport ?: run {
            mutableMessage.value = "Sending is not configured. Your draft stays on this device."
            return
        }
        mutableSending.value = true
        mutableMessage.value = null
        viewModelScope.launch {
            try {
                submitDurably(draft, transport, saveDraft = { persist() }, saveReceipt = { receipt ->
                    persist { it.copy(receipt = receipt) }
                })
                mutableMessage.value = "Received and saved. Publication is not guaranteed."
                emit("submission", "success")
            } catch (error: CancellationException) {
                throw error
            } catch (_: Exception) {
                mutableMessage.value = "No durable receipt saved. Your draft is retained; retry sends the same ID."
                emit("submission", "failure")
            } finally {
                mutableSending.value = false
            }
        }
    }

    fun newDraft() {
        if (!mutableSending.value) change { it.copy(draft = Draft(), receipt = null, reviewingDraft = false) }
    }

    fun clearMessage() { mutableMessage.value = null }
}
