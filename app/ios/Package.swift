// swift-tools-version: 5.9
import PackageDescription

// Portable UI policy tests; the actual iOS application is defined in project.yml.
let package = Package(
    name: "RecipeWorkshopPolicy",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [.library(name: "RecipeWorkshopPolicy", targets: ["RecipeWorkshopPolicy"])],
    dependencies: [.package(path: "../ios-core")],
    targets: [
        .target(
            name: "RecipeWorkshopPolicy",
            dependencies: [.product(name: "RecipeCore", package: "ios-core")],
            path: "Sources/Support"
        ),
        .testTarget(
            name: "RecipeWorkshopPolicyTests",
            dependencies: ["RecipeWorkshopPolicy"],
            path: "Tests"
        )
    ]
)
