import SwiftUI
import RecipeCore

struct FilterEditor: View {
    @Binding var filters: RecipeFilters
    let scope: String
    let matchCount: Int
    let apply: () -> Void
    let close: () -> Void
    private let columns = [GridItem(.adaptive(minimum: 110), spacing: 8)]

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("Filters · \(scope)")
                    .font(.headline)
                    .accessibilityAddTraits(.isHeader)
                Spacer()
                Button("Reset") {
                    filters.maximumMinutes = nil
                    filters.diets = []
                }
                    .frame(minHeight: 44)
                Button("Close", systemImage: "xmark", action: close)
                    .labelStyle(.iconOnly)
                    .frame(minWidth: 44, minHeight: 44)
                    .accessibilityHint("Discards these filter edits.")
                    .accessibilityIdentifier("filters.close")
            }
            .padding(.horizontal, 16)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    Text("Preview time and dietary choices for \(scope). Nothing changes until you apply. Choose meals separately from the meal menu.")
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                    VStack(alignment: .leading, spacing: 12) {
                        SectionEyebrow(text: "Maximum total time")
                        LazyVGrid(columns: columns, spacing: 8) {
                            FilterChoice(title: "Any time", selected: filters.maximumMinutes == nil) {
                                filters.maximumMinutes = nil
                            }
                            ForEach([15, 30, 45, 60], id: \.self) { minutes in
                                FilterChoice(title: "\(minutes) min", selected: filters.maximumMinutes == minutes) {
                                    filters.maximumMinutes = minutes
                                }
                                .accessibilityIdentifier("filter.time.\(minutes)")
                            }
                        }
                    }
                    VStack(alignment: .leading, spacing: 12) {
                        SectionEyebrow(text: "Dietary labels")
                        ForEach(Diet.allCases, id: \.rawValue) { diet in
                            Toggle(diet.title, isOn: Binding(
                                get: { filters.diets.contains(diet) },
                                set: {
                                    if $0 { filters.diets.insert(diet) }
                                    else { filters.diets.remove(diet) }
                                }
                            ))
                            .frame(minHeight: 44)
                            .accessibilityIdentifier("filter.diet.\(diet.rawValue)")
                        }
                        Text("Vegetarian is the whole catalog, not a filter. Labels do not guarantee an allergen-free kitchen; check every ingredient.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                }
                .padding(20)
            }
            Divider()
            VStack(alignment: .leading, spacing: 12) {
                Text("\(matchCount) \(matchCount == 1 ? "match" : "matches") in \(scope)")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .accessibilityIdentifier("filters.count")
                Button("Apply filters", action: apply)
                    .buttonStyle(PrimaryAction())
                    .accessibilityIdentifier("filters.apply")
            }
            .padding(20)
        }
        .background(WorkshopTheme.paper)
    }
}

private struct FilterChoice: View {
    let title: String
    let selected: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 4) {
                if selected { Image(systemName: "checkmark") }
                Text(title)
            }
            .font(.subheadline.weight(.semibold))
            .frame(maxWidth: .infinity, minHeight: 44)
            .padding(.horizontal, 8)
            .foregroundStyle(selected ? WorkshopTheme.buttonInk : WorkshopTheme.ink)
            .background(selected ? WorkshopTheme.accent : Color.clear, in: Capsule())
            .overlay(Capsule().stroke(.secondary.opacity(0.5), lineWidth: 1))
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(selected ? [.isSelected] : [])
    }
}
