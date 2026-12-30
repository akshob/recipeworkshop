import SwiftUI
import RecipeCore

@MainActor
struct ContributionView: View {
    @Bindable var store: WorkshopStore
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var dynamicTypeSize
    @State private var page = Page.write
    @State private var confirmDiscard = false
    @State private var confirmSend = false
    @FocusState private var focusedField: Field?

    var body: some View {
        NavigationStack {
            GeometryReader { geometry in
                let wide = geometry.size.width >= 760 && !dynamicTypeSize.isAccessibilitySize
                HStack(spacing: 0) {
                    Group {
                        if page == .review {
                            review(wide: wide)
                        } else if page == .preview && !wide {
                            preview
                        } else {
                            editor
                        }
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    if wide {
                        Divider()
                        preview.frame(maxWidth: .infinity, maxHeight: .infinity)
                    }
                }
                .safeAreaInset(edge: .bottom, spacing: 0) { footer(wide: wide) }
                .toolbar {
                    ToolbarItemGroup(placement: .keyboard) {
                        Spacer()
                        Button("Done") { focusedField = nil }
                    }
                }
            }
            .background(WorkshopTheme.paper)
            .foregroundStyle(WorkshopTheme.ink)
            .disabled(store.isSendingContribution)
            .navigationTitle(page == .review ? "Review draft" : (page == .preview ? "Recipe preview" : "Write a recipe"))
            .navigationBarTitleDisplayMode(.inline)
            .interactiveDismissDisabled(store.isSendingContribution)
            .onChange(of: page) { _, _ in focusedField = nil }
            .confirmationDialog("Delete this draft from this device?", isPresented: $confirmDiscard, titleVisibility: .visible) {
                Button("Delete draft", role: .destructive) {
                    store.clearContribution()
                    page = .write
                }
                Button("Keep draft", role: .cancel) {}
            }
            .confirmationDialog("Send this draft to the local test service?", isPresented: $confirmSend, titleVisibility: .visible) {
                Button("Send") { Task { await store.submitContribution() } }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text("This sends the title, ingredients, method, permission and any optional contact or credit. Nothing is published automatically.")
            }
        }
    }

    private var editor: some View {
        Form {
            Section {
                Text("From your kitchen.")
                    .font(.title2).fontDesign(.serif)
                Text("Your private draft saves on this device as you write. No account needed. Preview it, then review permission and optional credit before choosing to send.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
            }
            Section("Recipe title · required") {
                TextField("Recipe title", text: $store.state.contribution.title, axis: .vertical)
                    .focused($focusedField, equals: .title)
                    .accessibilityLabel("Recipe title, required")
                    .accessibilityIdentifier("draft.title")
                tooLong(store.state.contribution.title, maximum: 160, label: "title")
            }
            Section {
                TextEditor(text: $store.state.contribution.ingredients)
                    .frame(minHeight: 140)
                    .focused($focusedField, equals: .ingredients)
                    .accessibilityLabel("Ingredients, required")
                    .accessibilityIdentifier("draft.ingredients")
                tooLong(store.state.contribution.ingredients, maximum: 4000, label: "ingredients")
            } header: {
                Text("Ingredients · required")
            } footer: {
                Text("One ingredient per line, with quantities and units.")
            }
            Section {
                TextEditor(text: $store.state.contribution.steps)
                    .frame(minHeight: 180)
                    .focused($focusedField, equals: .steps)
                    .accessibilityLabel("Method steps, required")
                    .accessibilityIdentifier("draft.steps")
                tooLong(store.state.contribution.steps, maximum: 6000, label: "method")
            } header: {
                Text("Method · required")
            } footer: {
                Text("One step per line, in cooking order. Include times and safety details you know; nothing is inferred.")
            }
            Section {
                Button("Delete draft", role: .destructive) { confirmDiscard = true }
                    .accessibilityIdentifier("draft.delete")
            } footer: {
                Text("Write only recipes you created or have permission to submit. No imported photos, estimated times or invented recipe metadata are added.")
            }
        }
        .scrollContentBackground(.hidden)
        .background(WorkshopTheme.paper)
    }

    private var preview: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 24) {
                SectionEyebrow(text: "Private draft · preview")
                    .foregroundStyle(WorkshopTheme.accent)
                    .accessibilityIdentifier("draft.previewHeading")
                Text(store.state.contribution.title.isEmpty ? "Untitled recipe" : store.state.contribution.title)
                    .font(.largeTitle).fontDesign(.serif)
                    .accessibilityAddTraits(.isHeader)
                Text("Not in the catalog. An editor reviews every contribution and its rights before publication.")
                    .font(.subheadline).foregroundStyle(.secondary)
                Divider()
                draftSection("Ingredients", text: store.state.contribution.ingredients, numbered: false)
                draftSection("Method", text: store.state.contribution.steps, numbered: true)
            }
            .textSelection(.enabled)
            .frame(maxWidth: 650, alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .center)
            .padding(24)
        }
        .background(WorkshopTheme.surface)
        .accessibilityIdentifier("draft.previewContent")
    }

    private func review(wide: Bool) -> some View {
        Form {
            Section {
                Text(store.state.contribution.title)
                    .font(.title2).fontDesign(.serif)
                Text("Check your recipe in Preview. Contact is private; credit is what you would like published. Both are optional and separate from publication permission.")
                    .font(.subheadline).foregroundStyle(.secondary)
                if !wide {
                    Button("Preview recipe") { page = .preview }
                        .accessibilityIdentifier("draft.reviewPreview")
                }
            }
            Section("Optional") {
                TextField("Private contact for editorial questions", text: $store.state.contribution.contact)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .keyboardType(.emailAddress)
                    .focused($focusedField, equals: .contact)
                    .accessibilityIdentifier("draft.contact")
                tooLong(store.state.contribution.contact, maximum: 254, label: "contact")
                TextField("Credit / name to publish", text: $store.state.contribution.credit)
                    .focused($focusedField, equals: .credit)
                    .accessibilityIdentifier("draft.credit")
                tooLong(store.state.contribution.credit, maximum: 160, label: "credit")
            }
            Section {
                Toggle(
                    "I created this recipe or have permission to submit it for review and publication.",
                    isOn: $store.state.contribution.permission
                )
                .accessibilityIdentifier("draft.permission")
            } header: {
                Text("Publication permission · required")
            } footer: {
                Text("Do not paste someone else's instructions without permission. Permission to submit never publishes automatically.")
            }
            Section {
                serviceStatus
                if let status = store.contributionStatus {
                    Text(status).font(.subheadline).textSelection(.enabled)
                }
                if !store.state.contribution.isValid {
                    Text("To send, add a title, ingredients and method, keep all fields within their limits, and grant permission.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            } footer: {
                Text("A failed send keeps the same draft reference for a safe retry. No background sends or automatic retries.")
            }
        }
        .scrollContentBackground(.hidden)
        .background(WorkshopTheme.paper)
    }

    private var serviceStatus: some View {
        Group {
            if store.endpoint == nil {
                Label("No public submission service is connected. Keep your draft here; Send is unavailable.", systemImage: "lock")
            } else {
                Label(
                    store.isOnline ? "Local test service only. Use synthetic test content." : "Offline. Your draft stays here; nothing sends automatically.",
                    systemImage: store.isOnline ? "desktopcomputer" : "wifi.slash"
                )
            }
        }
        .font(.subheadline).foregroundStyle(.secondary)
    }

    private func footer(wide: Bool) -> some View {
        VStack(spacing: 10) {
            Divider()
            HStack(spacing: 12) {
                // Dedicated icon controls survive the cover's icon-only system
                // rail and stay reachable without scrolling the form.
                draftControl("Close", symbol: "xmark", identifier: "draft.close") {
                    focusedField = nil
                    dismiss()
                }
                .accessibilityHint("Your draft stays on this device.")
                if page != .write {
                    draftControl("Edit", symbol: "square.and.pencil", identifier: "draft.edit") {
                        page = .write
                    }
                } else if !wide {
                    draftControl("Preview", symbol: "eye", identifier: "draft.preview") {
                        page = .preview
                    }
                }
                if page == .review {
                    Button(store.isSendingContribution ? "Sending…" : "Send for review") {
                        focusedField = nil
                        confirmSend = true
                    }
                    .buttonStyle(PrimaryAction())
                    .disabled(!store.canSendContribution)
                    .accessibilityIdentifier("draft.send")
                } else {
                    Button("Review draft") { page = .review }
                        .buttonStyle(PrimaryAction())
                        .disabled(!store.state.contributionReadyForReview)
                        .accessibilityIdentifier("draft.review")
                }
            }
            .padding(.horizontal, 20)
            Text(store.storageNotice ?? "Draft kept on this device · nothing is published")
                .font(.caption).foregroundStyle(.secondary)
                .padding(.horizontal, 20)
                .accessibilityIdentifier("draft.saveStatus")
        }
        .padding(.bottom, 12)
        .background(WorkshopTheme.paper)
    }

    private func draftControl(
        _ title: String, symbol: String, identifier: String, action: @escaping () -> Void
    ) -> some View {
        Button(title, systemImage: symbol, action: action)
            .labelStyle(.iconOnly)
            .buttonStyle(.bordered)
            .frame(minWidth: 44, minHeight: 44)
            .accessibilityLabel(title)
            .accessibilityIdentifier(identifier)
    }

    @ViewBuilder
    private func draftSection(_ title: String, text: String, numbered: Bool) -> some View {
        let lines = text.split(whereSeparator: \.isNewline).map {
            $0.trimmingCharacters(in: .whitespacesAndNewlines)
        }.filter { !$0.isEmpty }
        VStack(alignment: .leading, spacing: 16) {
            SectionEyebrow(text: title)
            if lines.isEmpty {
                Text("Add \(title.lowercased()) in the editor.")
                    .foregroundStyle(.secondary)
            }
            ForEach(Array(lines.enumerated()), id: \.offset) { index, line in
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    if numbered {
                        Text("\(index + 1).").foregroundStyle(WorkshopTheme.accent)
                    }
                    Text(line).frame(maxWidth: .infinity, alignment: .leading)
                }
            }
        }
    }

    @ViewBuilder
    private func tooLong(_ value: String, maximum: Int, label: String) -> some View {
        if value.utf8.count > maximum {
            Label("The \(label) is too long. Shorten it before sending.", systemImage: "exclamationmark.triangle")
                .font(.footnote).foregroundStyle(.red)
        }
    }

    private enum Field: Hashable {
        case title, ingredients, steps, contact, credit
    }

    private enum Page {
        case write, preview, review
    }
}
