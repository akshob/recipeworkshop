package org.recipeworkshop.android

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.window.layout.FoldingFeature

@Composable
fun SubmissionContent(
    state: AppState,
    sending: Boolean,
    canSend: Boolean,
    edit: ((Draft) -> Draft) -> Unit,
    send: () -> Unit,
    newDraft: () -> Unit,
    fold: FoldingFeature?,
    change: ChangeState,
) {
    val draft = state.draft
    val editable = !sending && state.receipt == null
    val form: @Composable () -> Unit = {
        DraftColumn(state, if (state.reviewingDraft) "draft-review" else "draft-editor", change) {
            if (!state.reviewingDraft) {
                Text("From your kitchen", style = MaterialTheme.typography.headlineLarge)
                Text("A private draft, kept on this device. Nothing goes public automatically.")
                DraftField("Recipe title", draft.title, 160, editable, singleLine = true) { value -> edit { it.copy(title = value) } }
                DraftField("Ingredients — one per line", draft.ingredients, 4_000, editable, minLines = 4) { value -> edit { it.copy(ingredients = value) } }
                DraftField("Method — one step per line", draft.steps, 6_000, editable, minLines = 5) { value -> edit { it.copy(steps = value) } }
                Text("Changes save locally as you write. Only share a recipe you have permission to publish.", style = MaterialTheme.typography.bodySmall)
                Button(onClick = { change { it.copy(reviewingDraft = true) } }, modifier = Modifier.fillMaxWidth()) { Text("Review draft") }
            } else {
                ReviewFields(state, sending, canSend, edit, send, newDraft, change)
            }
        }
    }
    val preview: @Composable () -> Unit = {
        DraftColumn(state, "draft-preview", change) { DraftPreview(draft) }
    }
    AdaptivePanes(
        fold,
        first = if (state.reviewingDraft) preview else form,
        second = if (state.reviewingDraft) form else preview,
        compact = {
            if (state.reviewingDraft) DraftColumn(state, "draft-review-compact", change) {
                DraftPreview(draft)
                HorizontalDivider()
                ReviewFields(state, sending, canSend, edit, send, newDraft, change)
            } else form()
        },
    )
}

@Composable
private fun ReviewFields(
    state: AppState, sending: Boolean, canSend: Boolean, edit: ((Draft) -> Draft) -> Unit,
    send: () -> Unit, newDraft: () -> Unit, change: ChangeState,
) {
    val draft = state.draft
    val editable = !sending && state.receipt == null
    Text("Before you share", style = MaterialTheme.typography.headlineMedium)
    Text("An editor reviews every contribution. Nothing goes public automatically.")
    draft.copy(permission = true).validationError()?.let { Text(it, color = MaterialTheme.colorScheme.error) }
    DraftField("Contact (optional)", draft.contact, 254, editable, singleLine = true) { value -> edit { it.copy(contact = value) } }
    DraftField("Credit / name (optional)", draft.credit, 160, editable, singleLine = true) { value -> edit { it.copy(credit = value) } }
    CheckRow(
        "I have the right to share this recipe and give permission for Recipe Workshop to publish it.",
        draft.permission, editable,
    ) { edit { it.copy(permission = !it.permission) } }
    Text("Publication permission is separate from optional usage & reliability sharing. Contact and credit may be left blank.", style = MaterialTheme.typography.bodySmall)
    if (!canSend) Text("Sending is not configured in this build. Your recipe remains a local draft.", color = MaterialTheme.colorScheme.secondary)
    if (state.receipt == null) {
        Button(onClick = send, enabled = !sending && canSend, modifier = Modifier.fillMaxWidth()) { Text(if (sending) "Waiting for a receipt…" else "Send recipe") }
        Text("Draft retained on failure. Retry uses the same draft ID. Receipt requires a matching service response and a durable local write.", style = MaterialTheme.typography.bodySmall)
    } else {
        Text("Recipe received", style = MaterialTheme.typography.headlineSmall)
        Text("Receipt: ${state.receipt.id}. Receipt is not a promise of publication.")
        OutlinedButton(onClick = newDraft) { Text("Start a new draft") }
    }
    TextButton(onClick = { change { it.copy(reviewingDraft = false) } }) { Text("Edit recipe") }
}

@Composable
private fun DraftColumn(state: AppState, key: String, change: ChangeState, content: @Composable () -> Unit) {
    Column(
        Modifier.fillMaxSize().verticalScroll(savedScroll(state, key, change)).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) { content() }
}

@Composable
private fun DraftPreview(draft: Draft) {
    Text("RECIPE PREVIEW · PRIVATE DRAFT", color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.labelLarge)
    Text(draft.title.ifBlank { "Untitled recipe" }, style = MaterialTheme.typography.headlineLarge)
    Text("Ingredients", style = MaterialTheme.typography.headlineSmall)
    val ingredients = draft.ingredients.lines().filter(String::isNotBlank)
    if (ingredients.isEmpty()) Text("Not added yet") else ingredients.forEach { Text("• $it") }
    Text("Method", style = MaterialTheme.typography.headlineSmall)
    val steps = draft.steps.lines().filter(String::isNotBlank)
    if (steps.isEmpty()) Text("Not added yet") else steps.forEachIndexed { index, step -> Text("${index + 1}. $step") }
}

@Composable
private fun DraftField(
    label: String, value: String, limit: Int, enabled: Boolean, singleLine: Boolean = false,
    minLines: Int = 1, onChange: (String) -> Unit,
) {
    val size = value.trim().utf8Size()
    OutlinedTextField(
        value, onValueChange = { if (it.length <= 40_000) onChange(it) },
        label = { Text(label) }, modifier = Modifier.fillMaxWidth(),
        enabled = enabled, singleLine = singleLine, minLines = minLines,
        isError = size > limit, supportingText = { Text("$size / $limit UTF-8 bytes") },
        keyboardOptions = KeyboardOptions(capitalization = if (singleLine) KeyboardCapitalization.None else KeyboardCapitalization.Sentences),
    )
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingsContent(state: AppState, change: ChangeState) {
    Column(
        Modifier.fillMaxSize().verticalScroll(savedScroll(state, "settings", change)).padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp),
    ) {
        Text("Your kitchen, your choice", style = MaterialTheme.typography.headlineMedium)
        Text("No account, ads, location, notifications, or background tracking. Favorites, cooking progress and drafts stay on this device. Android backup is disabled.")
        HorizontalDivider()
        Text("Appearance", style = MaterialTheme.typography.titleLarge)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Appearance.entries.forEach { appearance ->
                FilterChip(
                    selected = state.appearance == appearance,
                    onClick = { change { it.copy(appearance = appearance) } },
                    label = { Text(appearance.name.lowercase().label()) },
                )
            }
        }
        Text("Cooking always uses a dark counter to reduce glare.", style = MaterialTheme.typography.bodySmall)
        CheckRow("Larger cooking instructions", state.largerInstructions) {
            change { it.copy(largerInstructions = !it.largerInstructions) }
        }
        HorizontalDivider()
        Text("Usage & reliability", style = MaterialTheme.typography.titleLarge)
        CheckRow("Opt in to usage & reliability sharing", state.telemetryOptIn) {
            change { it.copy(telemetryOptIn = !it.telemetryOptIn) }
        }
        Text("Off by default. Separate from publication permission. Only allowlisted event names and coarse values with platform “android”; no recipe IDs, text, contact details or device identifiers.")
        Text("No production diagnostics or submission endpoint. Local development events require an explicitly configured loopback test service; nothing is queued for later.")
        HorizontalDivider()
        Button(onClick = { change { it.copy(screen = Screen.SUBMISSION) } }) {
            Text(if (state.hasDraft) "Continue your draft" else "Write a recipe")
        }
        TextButton(onClick = { change { it.copy(screen = Screen.HOME) } }) { Text("Back to recipes") }
        HorizontalDivider()
        Text("About this collection", style = MaterialTheme.typography.titleLarge)
        Text(
            when {
                BuildConfig.DEMO_CATALOG -> "Debug uses synthetic demonstration recipes, not publication-approved content. Public catalog refresh is disabled."
                BuildConfig.DEBUG -> "Debug has no synthetic catalog bundled. Public catalog refresh is disabled."
                else -> "Owner-approved vegetarian recipes are bundled and available offline. Launch and foreground may check the read-only recipeworkshop.in catalog, at most once per 6 hours. Refresh manually in Explore."
            },
        )
    }
}
