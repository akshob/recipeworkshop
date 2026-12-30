import SwiftUI
import UIKit
import RecipeCore

enum WorkshopTheme {
    static let paper = adaptive(light: 0xFAF9F6, dark: 0x121311)
    static let surface = adaptive(light: 0xFFFFFF, dark: 0x20211E)
    static let ink = adaptive(light: 0x191918, dark: 0xF7F5EF)
    static let accent = adaptive(light: 0xB93819, dark: 0xFF795B)
    static let buttonInk = adaptive(light: 0xFFFFFF, dark: 0x171715)
    static let wash = adaptive(light: 0xF8E4DC, dark: 0x482C27)
    static let cookingPaper = Color(red: 0.071, green: 0.075, blue: 0.067)
    static let cream = Color(red: 0.969, green: 0.961, blue: 0.937)
    static let brass = Color(red: 0.961, green: 0.776, blue: 0.365)

    private static func adaptive(light: UInt32, dark: UInt32) -> Color {
        Color(UIColor { traits in
            let rgb = traits.userInterfaceStyle == .dark ? dark : light
            return UIColor(
                red: CGFloat((rgb >> 16) & 255) / 255,
                green: CGFloat((rgb >> 8) & 255) / 255,
                blue: CGFloat(rgb & 255) / 255, alpha: 1
            )
        })
    }
}

extension Meal {
    var title: String { rawValue.capitalized }
}

extension Diet {
    var title: String {
        switch self {
        case .vegan: return "Vegan"
        case .dairyFree: return "Dairy-free"
        case .glutenFree: return "Gluten-free"
        }
    }
}

extension Recipe {
    var bundledPhoto: UIImage? {
        bundledPhotoName.flatMap { UIImage(named: $0) }
    }

    var roleTitle: String {
        switch role {
        case "pantry": return "Pantry staple"
        case "accompaniment": return "Accompaniment"
        case "dish": return "Dish · no meal assigned"
        default: return "Dish"
        }
    }
}

struct SectionEyebrow: View {
    let text: String

    var body: some View {
        Text(text.uppercased())
            .font(.caption.weight(.bold))
            .tracking(1.5)
            .accessibilityAddTraits(.isHeader)
    }
}

struct PrimaryAction: ButtonStyle {
    var isLight = false
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.headline)
            .frame(maxWidth: .infinity, minHeight: 44)
            .padding(.horizontal, 12)
            .padding(.vertical, 4)
            .foregroundStyle(isLight ? WorkshopTheme.cookingPaper : WorkshopTheme.buttonInk)
            .background(isLight ? WorkshopTheme.brass : WorkshopTheme.accent)
            .clipShape(RoundedRectangle(cornerRadius: 12))
            .opacity(!isEnabled ? 0.45 : (configuration.isPressed ? 0.75 : 1))
    }
}

struct Notice: View {
    let text: String
    var symbol = "info.circle"

    var body: some View {
        Label(text, systemImage: symbol)
            .font(.footnote)
            .foregroundStyle(.secondary)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(12)
            .background(.quaternary, in: RoundedRectangle(cornerRadius: 12))
            .accessibilityElement(children: .combine)
    }
}

struct ShelfEmptyState: View {
    let title: String
    let message: String
    let symbol: String
    let actionTitle: String
    var actionIdentifier = "empty.action"
    let action: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            Image(systemName: symbol)
                .font(.largeTitle)
                .foregroundStyle(WorkshopTheme.accent)
                .accessibilityHidden(true)
            Text(title)
                .font(.largeTitle.weight(.medium))
                .fontDesign(.serif)
                .accessibilityAddTraits(.isHeader)
            Text(message)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Button(actionTitle, action: action)
                .buttonStyle(PrimaryAction())
                .accessibilityIdentifier(actionIdentifier)
        }
        .frame(maxWidth: 560, alignment: .leading)
        .padding(24)
        .background(WorkshopTheme.surface, in: RoundedRectangle(cornerRadius: 20))
    }
}

struct RecipeMetadata: View {
    let recipe: Recipe

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 18) { time; yield }
            VStack(alignment: .leading, spacing: 8) { time; yield }
        }
        .font(.subheadline)
        .foregroundStyle(.secondary)
    }

    private var time: some View { Label("\(recipe.minutes) min", systemImage: "clock") }
    private var yield: some View { Label(recipe.servings, systemImage: "person.2") }
}

// Only catalog-named assets already bundled with this app are eligible.
// No network image loader, private gallery, placeholder food, or copied artwork.
struct RecipePhoto: View {
    let recipe: Recipe
    var height: CGFloat = 210

    var body: some View {
        if let image = recipe.bundledPhoto {
            Image(uiImage: image)
                .resizable()
                .scaledToFill()
                .frame(maxWidth: .infinity)
                .frame(height: height)
                .clipped()
                .accessibilityHidden(true)
        }
    }
}

struct MealMenu: View {
    let selection: Meal?
    let current: Meal
    var isToday = true
    let choose: (Meal?) -> Void

    var body: some View {
        Menu {
            Button {
                choose(nil)
            } label: {
                Label(isToday ? "Automatic · local time" : "All meals & pantry",
                      systemImage: selection == nil ? "checkmark" : "clock")
            }
            ForEach(Meal.allCases, id: \.rawValue) { meal in
                Button {
                    choose(meal)
                } label: {
                    Label(meal.title, systemImage: selection == meal ? "checkmark" : "circle")
                }
                .accessibilityIdentifier("meal.\(meal.rawValue)")
            }
        } label: {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(isToday ? current.title : (selection?.title ?? "All meals"))
                    .font(isToday ? .largeTitle : .subheadline)
                    .fontDesign(isToday ? .serif : .default)
                Image(systemName: "chevron.down").font(.caption.weight(.bold))
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .accessibilityLabel("Change meal")
        .accessibilityValue(selection?.title ?? (isToday ? "Automatic · \(current.title)" : "All meals"))
        .accessibilityIdentifier(isToday ? "today.meal" : "shelf.meal")
    }
}

@MainActor
struct SavedContinuity: View {
    @Bindable var store: WorkshopStore
    let resume: () -> Void
    let write: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            if let progress = store.state.cooking {
                Button(action: resume) {
                    VStack(alignment: .leading, spacing: 10) {
                        SectionEyebrow(text: "Continue cooking")
                        Text(progress.recipe.title).font(.title2).fontDesign(.serif)
                        Text("Step \(progress.safeStep + 1) of \(progress.recipe.steps.count) · \(progress.checkedIngredients.count) ingredients checked")
                            .font(.subheadline)
                        Label("Resume cooking", systemImage: "arrow.right")
                            .font(.headline)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(20)
                    .background(WorkshopTheme.wash, in: RoundedRectangle(cornerRadius: 16))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("cooking.resume")
            }
            Button(action: write) {
                Label(
                    store.state.contribution.title.isEmpty ? "Write a recipe" : "Continue draft: \(store.state.contribution.title)",
                    systemImage: "square.and.pencil"
                )
                .frame(minHeight: 44)
                .multilineTextAlignment(.leading)
            }
            .accessibilityIdentifier("draft.continue")
        }
    }
}
