import SwiftUI
import RecipeCore

@MainActor
struct WorkshopSettingsView: View {
    @Bindable var store: WorkshopStore
    @Environment(\.dismiss) private var dismiss
    @State private var endpointText: String
    @State private var confirmReset = false

    init(store: WorkshopStore) {
        self.store = store
        _endpointText = State(initialValue: store.state.localEndpoint)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("Your cookbook") {
                    Text("Today follows local time unless you choose a meal. Its meal menu applies immediately. Time and dietary filters apply only after confirmation.")
                    Text("Explore and Saved keep their own searches, meal choices and filters. Changing one shelf never narrows another.")
                }
                diagnosticsSettings
#if DEBUG
                developmentSettings
#endif
                Section("On this device") {
                    Text("Favorites, filters, cooking progress and contribution drafts are stored locally, excluded from backup. Deleting the app removes them. There is no account or cross-device sync.")
                        .font(.subheadline)
                    if let notice = store.storageNotice {
                        Label(notice, systemImage: "exclamationmark.triangle")
                            .font(.subheadline)
                    }
                    if let receipt = store.state.lastReceipt {
                        LabeledContent("Last local submission", value: receipt)
                            .textSelection(.enabled)
                    }
                    Button("Reset local data", role: .destructive) {
                        confirmReset = true
                    }
                    .disabled(store.isSendingContribution || store.isRefreshing)
                }
                Section("About this build") {
                    Text("Recipe Workshop · native v1 prototype")
                    Text("iOS 17 and later. Approved recipes are bundled for offline use. The read-only HTTPS catalog is checked on launch and foreground, at most once per six hours; Refresh checks on demand. No live submissions, diagnostics collection, accounts or analytics SDK.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .scrollContentBackground(.hidden)
            .background(WorkshopTheme.paper)
            .toolbar {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Done") { dismiss() }
                }
            }
            .confirmationDialog("Reset all local app data?", isPresented: $confirmReset, titleVisibility: .visible) {
                Button("Reset local data", role: .destructive) {
                    store.resetLocalData()
                    endpointText = store.state.localEndpoint
                }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("This deletes saved recipes, filters, cooking progress, the contribution draft, local receipts, diagnostics and the downloaded catalog. It cannot undo a send already received by a local test service.")
            }
        }
    }

    private var diagnosticsSettings: some View {
        Section {
            Toggle("Share usage diagnostics", isOn: Binding(
                get: { store.state.diagnostics.isEnabled },
                set: { store.setDiagnosticsEnabled($0) }
            ))
            .accessibilityIdentifier("settings.diagnostics")
            Text("Optional, off by default. Only coarse actions and outcomes are queued—never recipe titles or IDs, contribution text, contact details, account/device identifiers or raw errors.")
                .font(.footnote)
                .foregroundStyle(.secondary)
            Text("This build has no production collection. Diagnostics stay on this device unless you explicitly send a batch to your local test service. No background uploads.")
                .font(.footnote)
                .foregroundStyle(.secondary)
            LabeledContent("Pending on this device", value: "\(store.state.diagnostics.events.count) / \(DiagnosticQueue.maximumCount)")
            if !store.state.diagnostics.events.isEmpty {
                DisclosureGroup("See pending diagnostics") {
                    ForEach(Array(store.state.diagnostics.events.enumerated()), id: \.offset) { _, event in
                        LabeledContent(event.name, value: event.value)
                            .font(.caption.monospaced())
                    }
                }
            }
            Button(store.isSendingDiagnostics ? "Sending…" : "Send local test batch (up to 25)") {
                store.sendDiagnostics()
            }
            .disabled(!store.canSendDiagnostics)
            Button("Delete pending diagnostics", role: .destructive) {
                store.clearDiagnostics()
            }
            .disabled(store.state.diagnostics.events.isEmpty && !store.isSendingDiagnostics)
            if let status = store.diagnosticStatus {
                Text(status)
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
        } header: {
            Text("Privacy & consent")
        } footer: {
            Text("Turning this off deletes the queue and cancels an active send where possible. Data already received by the local service cannot be recalled. The queue keeps the newest 100 events; failures wait for your next explicit send.")
        }
    }

#if DEBUG
    private var developmentSettings: some View {
        Section {
            TextField("http://127.0.0.1:18787", text: $endpointText)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .keyboardType(.URL)
                .accessibilityLabel("Loopback test service address")
            Button("Use local test service") {
                store.state.localEndpoint = endpointText.trimmingCharacters(in: .whitespacesAndNewlines)
            }
            .disabled(LocalEndpoint.parse(endpointText) == nil)
            if !endpointText.isEmpty, LocalEndpoint.parse(endpointText) == nil {
                Text("Use http://127.0.0.1 followed by an explicit port. No hostnames, credentials, paths, queries, HTTPS or remote addresses.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }
            if let endpoint = store.endpoint {
                LabeledContent("Connected configuration", value: endpoint.absoluteString)
                    .font(.caption)
                    .textSelection(.enabled)
                Button("Disconnect", role: .destructive) {
                    store.state.localEndpoint = ""
                    endpointText = ""
                }
                Button(store.isRefreshing ? "Refreshing…" : "Refresh local catalog") {
                    Task { await store.refresh() }
                }
                .disabled(store.isRefreshing || !store.isOnline || store.isDemoCatalog)
            }
            Text(store.catalogStatus)
                .font(.footnote)
                .foregroundStyle(.secondary)
            Label(store.isOnline ? "Network available" : "Offline", systemImage: store.isOnline ? "wifi" : "wifi.slash")
                .font(.footnote)
        } header: {
            Text("Development · local only")
        } footer: {
            Text("Explicit actions only. Submit: /v1/submissions. Diagnostics: /v1/events. Catalog: /catalog/v1/recipes.json. Redirects are rejected. This configuration and all outgoing service access are disabled in Release builds.")
        }
    }
#endif
}
