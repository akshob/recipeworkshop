// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "RecipeCore",
    platforms: [.iOS(.v17)],
    products: [.library(name: "RecipeCore", targets: ["RecipeCore"])],
    targets: [
        .target(name: "RecipeCore"),
        .testTarget(name: "RecipeCoreTests", dependencies: ["RecipeCore"])
    ]
)
