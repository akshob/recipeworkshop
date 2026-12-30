import SwiftUI
import RecipeCore

@MainActor
struct RecipeDetailView: View {
    @Bindable var store: WorkshopStore
    let recipe: Recipe
    let wide: Bool
    let startCooking: () -> Void
    @State private var confirmReplacingCook = false

    var body: some View {
        Group {
            if wide {
                VStack(alignment: .leading, spacing: 0) {
                    heading.padding(24)
                    Divider()
                    HStack(alignment: .top, spacing: 0) {
                        ScrollView { ingredients.padding(24) }
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                        Divider()
                        ScrollView { method.padding(24) }
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                    }
                }
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 28) {
                        heading
                        Divider()
                        ingredients
                        method
                    }
                    .padding(20)
                }
            }
        }
        .background(WorkshopTheme.paper)
        .safeAreaInset(edge: .bottom, spacing: 0) {
            VStack(spacing: 0) {
                Divider()
                Button(store.state.cooking?.recipe.id == recipe.id ? "Resume cooking" : "Start cooking") {
                    if let cooking = store.state.cooking, cooking.recipe.id != recipe.id {
                        confirmReplacingCook = true
                    } else {
                        startCooking()
                    }
                }
                .buttonStyle(PrimaryAction())
                .accessibilityIdentifier("recipe.cook")
                .disabled(recipe.steps.isEmpty)
                .frame(maxWidth: 560)
                .frame(maxWidth: .infinity, alignment: wide ? .trailing : .center)
                .padding(16)
            }
            .background(WorkshopTheme.paper)
        }
        .confirmationDialog(
            "Replace the current cooking session?",
            isPresented: $confirmReplacingCook,
            titleVisibility: .visible
        ) {
            Button("Start this recipe", role: .destructive, action: startCooking)
            Button("Keep current session", role: .cancel) {}
        } message: {
            Text("Starting another recipe clears the previous step and ingredient checklist.")
        }
    }

    private var heading: some View {
        Group {
            if wide, recipe.bundledPhoto != nil {
                HStack(alignment: .center, spacing: 24) {
                    RecipePhoto(recipe: recipe, height: 170).frame(width: 220)
                        .clipShape(RoundedRectangle(cornerRadius: 14))
                    headingCopy
                }
            } else {
                VStack(alignment: .leading, spacing: 20) {
                    RecipePhoto(recipe: recipe)
                    headingCopy
                }
            }
        }
    }

    private var headingCopy: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(recipe.title)
                .font(.largeTitle)
                .fontDesign(.serif)
                .accessibilityAddTraits(.isHeader)
            RecipeMetadata(recipe: recipe)
            if recipe.role == "dish" {
                Text(recipe.roleTitle).font(.subheadline).foregroundStyle(.secondary)
            }
            if let summary = recipe.summary, !summary.isEmpty {
                Text(summary).lineSpacing(4)
            }
            if let credit = recipe.credit {
                Text("Credit: \(credit)")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .accessibilityIdentifier("recipe.credit")
            }
            Label("Available offline", systemImage: "checkmark.circle")
                .font(.caption)
                .foregroundStyle(.secondary)
            if !recipe.diets.isEmpty {
                Text(recipe.diets.map(\.title).joined(separator: " · "))
                    .font(.subheadline)
            }
            Text("Check ingredients and packaging for your dietary needs.")
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var ingredients: some View {
        VStack(alignment: .leading, spacing: 16) {
            SectionEyebrow(text: "Ingredients")
            Text("Check off what is ready. Your checklist carries into cooking.")
                .font(.subheadline).foregroundStyle(.secondary)
            ForEach(Array(recipe.ingredients.enumerated()), id: \.offset) { index, ingredient in
                let checked = store.state.checkedIngredients(for: recipe).contains(index)
                Button {
                    store.state.toggleIngredient(index, for: recipe)
                } label: {
                    HStack(alignment: .firstTextBaseline, spacing: 12) {
                        Image(systemName: checked ? "checkmark.circle.fill" : "circle")
                            .foregroundStyle(WorkshopTheme.accent)
                            .accessibilityHidden(true)
                        Text(ingredient)
                            .strikethrough(checked)
                            .multilineTextAlignment(.leading)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(ingredient)
                .accessibilityValue(checked ? "Checked" : "Not checked")
                .accessibilityAddTraits(checked ? [.isSelected] : [])
                .accessibilityIdentifier("recipe.ingredient.\(index)")
                Divider()
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var method: some View {
        VStack(alignment: .leading, spacing: 20) {
            SectionEyebrow(text: "Method")
                .accessibilityIdentifier("recipe.method")
            ForEach(Array(recipe.steps.enumerated()), id: \.offset) { index, step in
                HStack(alignment: .firstTextBaseline, spacing: 12) {
                    Text("\(index + 1).")
                        .font(.headline)
                        .foregroundStyle(WorkshopTheme.accent)
                        .accessibilityHidden(true)
                    Text(step)
                        .lineSpacing(5)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .textSelection(.enabled)
                        .accessibilityLabel("Step \(index + 1). \(step)")
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
