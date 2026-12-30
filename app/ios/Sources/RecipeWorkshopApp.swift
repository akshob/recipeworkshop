import SwiftUI

@main
@MainActor
struct RecipeWorkshopApp: App {
    @State private var store = WorkshopStore()

    var body: some Scene {
        WindowGroup {
            WorkshopRootView(store: store)
                .tint(WorkshopTheme.accent)
        }
    }
}
