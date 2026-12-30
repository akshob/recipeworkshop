import SwiftUI
import RecipeCore

@MainActor
struct CookingView: View {
    @Bindable var store: WorkshopStore
    let progress: CookingProgress
    let wide: Bool
    let onFinish: () -> Void
    @State private var ingredientsExpanded = false
    @State private var confirmFinish = false
    @AccessibilityFocusState private var stepFocused: Bool

    var body: some View {
        Group {
#if compiler(>=6.3)
            if #available(iOS 27.1, *) {
                reservedRegionLayout
            } else {
                legacyLayout
            }
#else
            legacyLayout
#endif
        }
        .foregroundStyle(WorkshopTheme.cream)
        .background(WorkshopTheme.cookingPaper)
        .environment(\.colorScheme, .dark)
        .tint(WorkshopTheme.brass)
        .onChange(of: progress.safeStep) { _, _ in
            stepFocused = true
        }
        .confirmationDialog("Finish cooking?", isPresented: $confirmFinish, titleVisibility: .visible) {
            Button("Finish cooking", action: onFinish)
            Button("Keep cooking", role: .cancel) {}
        } message: {
            Text("This clears the current step and checklist. Your saved recipe stays.")
        }
    }

    private var legacyLayout: some View {
        Group {
            if wide {
                HStack(alignment: .top, spacing: 0) {
                    ingredientPane
                    Divider().overlay(WorkshopTheme.cream.opacity(0.35))
                    stepScroll(includeIngredients: false)
                        .safeAreaInset(edge: .bottom, spacing: 0) { cookingControls }
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            } else {
                stepScroll(includeIngredients: true)
                    .safeAreaInset(edge: .bottom, spacing: 0) { cookingControls }
            }
        }
    }

#if compiler(>=6.3)
    @available(iOS 27.1, *)
    private var reservedRegionLayout: some View {
        GeometryReader { proxy in
            let division = proxy.reservedRegions(kind: .division).first
            if let division, division.frame.width > division.frame.height {
                ArrangementView {
                    stepScroll(includeIngredients: false)
                } secondary: {
                    ingredientPane
                        .safeAreaInset(edge: .bottom, spacing: 0) { cookingControls }
                }
                .arrangementViewStyle(.split)
            } else if wide {
                ArrangementView {
                    ingredientPane
                } secondary: {
                    stepScroll(includeIngredients: false)
                        .safeAreaInset(edge: .bottom, spacing: 0) { cookingControls }
                }
                .arrangementViewStyle(.split)
            } else {
                stepScroll(includeIngredients: true)
                    .safeAreaInset(edge: .bottom, spacing: 0) { cookingControls }
            }
        }
    }
#endif

    private var ingredientPane: some View {
        ScrollView { checklist.padding(24) }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    private func stepScroll(includeIngredients: Bool) -> some View {
        ScrollViewReader { reader in
            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    VStack(alignment: .leading, spacing: 18) {
                        SectionEyebrow(text: "\(progress.recipe.title) · step \(progress.safeStep + 1) of \(progress.recipe.steps.count)")
                            .foregroundStyle(WorkshopTheme.brass)
                        Text(currentStep)
                            .font(.title.weight(.medium))
                            .lineSpacing(6)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityFocused($stepFocused)
                            .accessibilityIdentifier("cooking.step")
                            .accessibilityValue("Step \(progress.safeStep + 1)")
                        ProgressView(value: Double(progress.safeStep + 1), total: Double(max(1, progress.recipe.steps.count)))
                            .tint(WorkshopTheme.brass)
                            .accessibilityLabel("Cooking progress")
                            .accessibilityValue("Step \(progress.safeStep + 1) of \(progress.recipe.steps.count)")
                    }
                    .id("current-step")
                    currentIngredients(compact: includeIngredients)
                    if progress.recipe.steps.indices.contains(progress.safeStep + 1) {
                        VStack(alignment: .leading, spacing: 8) {
                            SectionEyebrow(text: "Next")
                                .foregroundStyle(WorkshopTheme.brass)
                            Text(progress.recipe.steps[progress.safeStep + 1])
                                .font(.body)
                                .lineSpacing(4)
                        }
                    } else {
                        Label("The last step. Finish when you are ready.", systemImage: "checkmark.circle")
                            .font(.subheadline)
                    }
                    if includeIngredients, progress.currentIngredientIndices != nil {
                        Divider().overlay(WorkshopTheme.cream.opacity(0.4))
                        Button {
                            ingredientsExpanded.toggle()
                        } label: {
                            HStack {
                                Label("Check ingredients", systemImage: "checklist")
                                Spacer()
                                Image(systemName: ingredientsExpanded ? "chevron.up" : "chevron.down")
                            }
                            .font(.headline)
                            .frame(minHeight: 44)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("Check ingredients")
                        .accessibilityValue(ingredientsExpanded ? "Expanded" : "Collapsed")
                        .accessibilityIdentifier("cooking.checklist")
                        if ingredientsExpanded {
                            checklist.padding(.top, 16)
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(24)
            }
            .onChange(of: progress.safeStep) { _, _ in
                reader.scrollTo("current-step", anchor: .top)
            }
        }
    }

    private var currentStep: String {
        guard progress.recipe.steps.indices.contains(progress.safeStep) else {
            return "Open the recipe to review its method."
        }
        return progress.recipe.steps[progress.safeStep]
    }

    @ViewBuilder
    private func currentIngredients(compact: Bool) -> some View {
        if let indices = progress.currentIngredientIndices {
            VStack(alignment: .leading, spacing: 12) {
                SectionEyebrow(text: "For this step")
                    .foregroundStyle(WorkshopTheme.brass)
                if indices.isEmpty {
                    Text("No ingredients assigned to this step.")
                        .font(.subheadline)
                }
                ForEach(indices, id: \.self) { index in
                    Text(progress.recipe.ingredients[index])
                        .font(.headline)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
            }
            .padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(WorkshopTheme.cream.opacity(0.08), in: RoundedRectangle(cornerRadius: 14))
            .accessibilityIdentifier("cooking.currentIngredients")
        } else if compact {
            checklist
        } else {
            Text("Use the full ingredient checklist. This recipe has no step-specific ingredient labels.")
                .font(.subheadline)
                .foregroundStyle(WorkshopTheme.cream)
        }
    }

    private var checklist: some View {
        VStack(alignment: .leading, spacing: 12) {
            SectionEyebrow(text: "Ingredients")
                .foregroundStyle(WorkshopTheme.brass)
            Text("Tap each ingredient as you get it ready.")
                .font(.subheadline)
            ForEach(Array(progress.recipe.ingredients.enumerated()), id: \.offset) { index, ingredient in
                let checked = progress.checkedIngredients.contains(index)
                let relevant = progress.currentIngredientIndices?.contains(index) == true
                Button {
                    store.state.cooking?.toggleIngredient(index)
                } label: {
                    HStack(alignment: .top, spacing: 12) {
                        Image(systemName: checked ? "checkmark.circle.fill" : "circle")
                            .font(.title3)
                            .foregroundStyle(WorkshopTheme.brass)
                            .accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: 6) {
                            if relevant {
                                Text("CURRENT STEP")
                                    .font(.caption.weight(.bold))
                                    .foregroundStyle(WorkshopTheme.brass)
                            }
                            Text(ingredient)
                                .strikethrough(checked)
                                .multilineTextAlignment(.leading)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .padding(.vertical, 10)
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(ingredient)
                .accessibilityValue("\(checked ? "Checked" : "Not checked")\(relevant ? ", current step" : "")")
                .accessibilityAddTraits(checked ? [.isSelected] : [])
                .accessibilityIdentifier("cooking.ingredient.\(index)")
                Divider().overlay(WorkshopTheme.cream.opacity(0.3))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var cookingControls: some View {
        VStack(spacing: 0) {
            Divider().overlay(WorkshopTheme.cream.opacity(0.35))
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 12) {
                    previousButton
                    nextButton
                }
                VStack(spacing: 12) {
                    nextButton
                    previousButton
                }
            }
            .padding(16)
        }
        .background(WorkshopTheme.cookingPaper)
    }

    private var previousButton: some View {
        Button {
            store.state.cooking?.move(by: -1)
        } label: {
            Label("Previous", systemImage: "chevron.left")
                .font(.headline)
                .frame(minHeight: 48)
                .padding(.horizontal, 12)
        }
        .buttonStyle(.plain)
        .foregroundStyle(WorkshopTheme.cream)
        .overlay(RoundedRectangle(cornerRadius: 12).stroke(WorkshopTheme.brass))
        .disabled(progress.safeStep == 0)
        .opacity(progress.safeStep == 0 ? 0.45 : 1)
        .accessibilityIdentifier("cooking.previous")
    }

    private var nextButton: some View {
        Button(progress.safeStep + 1 < progress.recipe.steps.count ? "Next step" : "Finish cooking") {
            if progress.safeStep + 1 < progress.recipe.steps.count {
                store.state.cooking?.move(by: 1)
            } else {
                confirmFinish = true
            }
        }
        .buttonStyle(PrimaryAction(isLight: true))
        .accessibilityIdentifier("cooking.next")
    }
}
