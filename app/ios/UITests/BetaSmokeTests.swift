import XCTest

final class BetaSmokeTests: XCTestCase {
    private var expectsDarkAppearance = false

    override func setUpWithError() throws {
        continueAfterFailure = false
        executionTimeAllowance = 240
    }

    @MainActor
    func testFirstLaunchDoesNotRequireAnAccountAndFiltersWork() throws {
        let app = isolatedApp(style: "Light")
        app.launch()

        let meal = app.buttons["today.meal"]
        XCTAssertTrue(meal.waitForExistence(timeout: 15))
        chooseMeal("Breakfast", in: app)
        XCTAssertTrue((meal.value as? String)?.contains("Breakfast") == true)
        screenshot(app, "01-approved-catalog-light")
        let filters = app.buttons["shelf.filters"]
        filters.tap()
        XCTAssertTrue(app.buttons["filter.time.15"].waitForExistence(timeout: 5))
        app.buttons["filter.time.15"].tap()
        screenshot(app, "02-draft-filters-before-apply")
        app.buttons["filters.close"].tap()
        XCTAssertEqual(filters.value as? String, "0 active filters", "Close discards draft choices")
        filters.tap()
        app.buttons["filter.time.30"].tap()
        app.buttons["filters.apply"].tap()
        XCTAssertEqual(filters.value as? String, "1 active filters")

        tapShelf("Explore", in: app)
        let search = app.textFields["explore.search"]
        XCTAssertTrue(search.waitForExistence(timeout: 5))
        XCTAssertEqual(app.buttons["shelf.filters"].value as? String, "0 active filters")
        XCTAssertFalse(app.buttons["catalog.refresh"].isEnabled, "UI-test sessions stay offline")
        let recipes = [
            ("pepper-rasam", "Pepper Rasam"), ("okra-sambar", "Okra Sambar"),
            ("rasam-powder", "Rasam Powder"), ("sambar-powder", "Sambar Powder"),
            ("chutney-powder", "Chutney Powder")
        ]
        for (id, title) in recipes {
            let open = app.buttons["recipe.open.\(id)"]
            XCTAssertTrue(open.exists, "The bundled \(title) is available in Explore")
            XCTAssertTrue(open.label.contains(title))
        }
        screenshot(app, "approved-explore-recipes")
        let pepper = app.buttons["recipe.open.pepper-rasam"]
        reveal(pepper, in: app)
        pepper.tap()
        XCTAssertTrue(app.staticTexts["Pepper Rasam"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["recipe.ingredient.0"].exists)
        XCTAssertTrue(app.staticTexts["recipe.method"].exists)
        XCTAssertTrue(app.buttons["recipe.cook"].isEnabled)
        XCTAssertFalse(shelfControl("Explore", in: app).exists)
        let credit = app.staticTexts["recipe.credit"]
        XCTAssertTrue(credit.exists)
        XCTAssertTrue(credit.label.contains("Soumya Roopkumar"))
        screenshot(app, "approved-pepper-rasam-credit")
        app.buttons["recipe.close"].tap()
        tapShelf("Saved", in: app)
        XCTAssertTrue(app.textFields["saved.search"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.buttons["shelf.filters"].value as? String, "0 active filters")
        tapShelf("Today", in: app)
        XCTAssertEqual(filters.value as? String, "1 active filters")
        screenshot(app, "03-today-independent-applied-filters")
        app.terminate()
        app.launch()
        XCTAssertTrue(meal.waitForExistence(timeout: 10))
        XCTAssertTrue((meal.value as? String)?.contains("Breakfast") == true)
        XCTAssertEqual(filters.value as? String, "1 active filters")
    }

    @MainActor
    func testPrivateDraftPreviewReviewAndRelaunchKeepSendingGated() {
        let app = isolatedApp(style: "Light")
        app.launch()
        XCTAssertTrue(app.buttons["today.meal"].waitForExistence(timeout: 15))
        openDraft(in: app)
        let title = app.descendants(matching: .any).matching(identifier: "draft.title").firstMatch
        XCTAssertTrue(title.waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["draft.review"].isEnabled)
        title.tap()
        title.typeText("UI test draft only")
        dismissKeyboard(app)
        let ingredients = app.textViews["draft.ingredients"]
        reveal(ingredients, in: app)
        ingredients.tap()
        ingredients.typeText("Test ingredient only")
        dismissKeyboard(app)
        let steps = app.textViews["draft.steps"]
        reveal(steps, in: app)
        steps.tap()
        steps.typeText("Test step only")
        dismissKeyboard(app)
        if app.buttons["draft.preview"].exists {
            app.buttons["draft.preview"].tap()
            XCTAssertTrue(app.staticTexts["draft.previewHeading"].waitForExistence(timeout: 5))
            screenshot(app, "04-private-draft-preview")
            app.buttons["draft.edit"].tap()
        } else {
            // Only accept the inline branch if a real preview is rendered.
            XCTAssertTrue(
                app.staticTexts["draft.previewHeading"].waitForExistence(timeout: 5),
                "A missing Preview control must not be mistaken for an expanded live preview"
            )
            screenshot(app, "04-private-draft-inline-preview")
        }
        app.buttons["draft.review"].tap()
        let permission = app.switches["draft.permission"]
        XCTAssertTrue(permission.waitForExistence(timeout: 5))
        reveal(permission, in: app)
        XCTAssertFalse(app.buttons["draft.send"].isEnabled, "No endpoint or implicit permission")
        permission.tap()
        XCTAssertFalse(app.buttons["draft.send"].isEnabled, "Permission does not connect a service")
        XCTAssertTrue(app.buttons["draft.close"].isHittable, "Close remains pinned and reachable in review")
        screenshot(app, "05-draft-review-send-gated")
        app.buttons["draft.close"].tap()
        app.terminate()
        app.launch()
        XCTAssertTrue(app.buttons["today.meal"].waitForExistence(timeout: 10))
        openDraft(in: app)
        XCTAssertTrue(title.waitForExistence(timeout: 5))
        XCTAssertEqual(title.value as? String, "UI test draft only")
        app.buttons["draft.close"].tap()
    }

    @MainActor
    func testPrivacyDiagnosticsAreOptionalAndDefaultOff() {
        let app = isolatedApp(style: "Light")
        app.launch()
        let more = app.buttons["navigation.more"]
        XCTAssertTrue(more.waitForExistence(timeout: 15))
        more.tap()
        let settings = app.buttons["navigation.settings"]
        if settings.waitForExistence(timeout: 2) {
            settings.tap()
        } else {
            app.buttons["Settings"].tap()
        }
        let diagnostics = app.switches["settings.diagnostics"]
        reveal(diagnostics, in: app)
        XCTAssertEqual(diagnostics.value as? String, "0", "Diagnostics are optional and default off")
        screenshot(app, "06-privacy-default-off")
    }

    @MainActor
    func testEmptyCatalogFallbackStillOffersPrivateDraftOffline() {
        let app = isolatedApp(style: "Light")
        app.launchEnvironment["RECIPEWORKSHOP_UI_TEST_CATALOG"] = #"{"version":1,"revision":1,"recipes":[]}"#
        app.launch()
        XCTAssertTrue(app.buttons["today.meal"].waitForExistence(timeout: 15))
        XCTAssertTrue(app.staticTexts["Your cookbook starts here."].exists)
        let write = app.buttons["empty.write"]
        reveal(write, in: app)
        write.tap()
        XCTAssertTrue(app.descendants(matching: .any).matching(identifier: "draft.title").firstMatch.waitForExistence(timeout: 5))
        XCTAssertFalse(app.buttons["draft.review"].isEnabled)
        screenshot(app, "empty-catalog-private-draft-offline")
        app.buttons["draft.close"].tap()
    }

    @MainActor
    func testSyntheticCookingFavoriteChecklistAndStepSurviveRelaunch() async throws {
        let app = isolatedApp(style: "Dark")
        let url = try XCTUnwrap(Bundle(for: BetaSmokeTests.self).url(forResource: "catalog.demo", withExtension: "json"))
        let data = try Data(contentsOf: url)
        XCTAssertLessThanOrEqual(data.count, 32_768)
        app.launchEnvironment["RECIPEWORKSHOP_UI_TEST_CATALOG"] = try XCTUnwrap(String(data: data, encoding: .utf8))
        app.launch()

        let meal = app.buttons["today.meal"]
        XCTAssertTrue(meal.waitForExistence(timeout: 15))
        XCTAssertTrue(app.staticTexts["Synthetic demo · not approved recipes"].exists)
        chooseMeal("Lunch", in: app)
        let open = app.buttons["recipe.open.demo-lemon-rice"]
        reveal(open, in: app)
        open.tap()
        let favorite = app.buttons["recipe.favorite"]
        XCTAssertTrue(favorite.waitForExistence(timeout: 5))
        favorite.tap()
        XCTAssertEqual(favorite.value as? String, "Saved")
        let readyIngredient = app.buttons["recipe.ingredient.0"]
        reveal(readyIngredient, in: app)
        readyIngredient.tap()
        XCTAssertEqual(readyIngredient.value as? String, "Checked")
        screenshot(app, "07-synthetic-recipe-takeover-dark")
        for title in ["Today", "Explore", "Saved"] {
            XCTAssertFalse(shelfControl(title, in: app).exists, "A recipe takeover hides \(title) navigation")
        }
        app.buttons["recipe.cook"].tap()
        let step = app.staticTexts["cooking.step"]
        XCTAssertTrue(step.waitForExistence(timeout: 5))
        XCTAssertEqual(step.value as? String, "Step 1")
        XCTAssertFalse(app.buttons["cooking.previous"].isEnabled)
        XCTAssertTrue(app.staticTexts["Tempering spices"].firstMatch.exists)
        let carriedIngredient = app.buttons["cooking.ingredient.0"]
        openChecklistIfNeeded(app, ingredient: carriedIngredient)
        XCTAssertTrue((carriedIngredient.value as? String)?.hasPrefix("Checked") == true)
        let ingredient = app.buttons["cooking.ingredient.2"]
        reveal(ingredient, in: app)
        ingredient.tap()
        XCTAssertTrue((ingredient.value as? String)?.hasPrefix("Checked") == true)
        app.buttons["cooking.next"].tap()
        XCTAssertEqual(step.value as? String, "Step 2")
        screenshot(app, "08-guided-step-two-with-supplied-ingredients")

        app.terminate()
        app.launch()
        XCTAssertTrue(step.waitForExistence(timeout: 10))
        XCTAssertEqual(step.value as? String, "Step 2")
        openChecklistIfNeeded(app, ingredient: ingredient)
        XCTAssertTrue((ingredient.value as? String)?.hasPrefix("Checked") == true)
        screenshot(app, "09-restored-step-and-checklist")
        app.buttons["cooking.close"].tap()
        XCTAssertTrue(favorite.waitForExistence(timeout: 5))
        XCTAssertEqual(favorite.value as? String, "Saved")
        app.buttons["recipe.close"].tap()
        tapShelf("Saved", in: app)
        let resume = app.buttons["cooking.resume"]
        reveal(resume, in: app)
        screenshot(app, "10-saved-resume")
        resume.tap()
        XCTAssertTrue(step.waitForExistence(timeout: 5))
        XCTAssertEqual(step.value as? String, "Step 2")

        let simulatorModel = try XCTUnwrap(
            ProcessInfo.processInfo.environment["SIMULATOR_MODEL_IDENTIFIER"],
            "The UI-test runner must identify its simulator before selecting layout acceptance"
        )
        let modelEvidence = XCTAttachment(string: "SIMULATOR_MODEL_IDENTIFIER=\(simulatorModel)")
        modelEvidence.name = "verified-simulator-model"
        modelEvidence.lifetime = .keepAlways
        add(modelEvidence)

        let previousOrientation = XCUIDevice.shared.orientation
        let window = app.windows.firstMatch
        switch simulatorModel {
        case "iPhone19,2": // Verified regular iPhone 18 Pro destination.
            addTeardownBlock {
                await MainActor.run {
                    XCUIDevice.shared.orientation = previousOrientation
                }
            }
            XCUIDevice.shared.orientation = .landscapeLeft
            // Read native frames on the main actor, not in a predicate callback.
            let deadline = ContinuousClock.now.advanced(by: .seconds(5))
            while window.frame.width <= window.frame.height, ContinuousClock.now < deadline {
                try await Task.sleep(for: .milliseconds(100))
            }
            XCTAssertGreaterThan(window.frame.width, window.frame.height, "The regular iPhone must resize to landscape")
        case "iPhone19,4": // Duo cover does not rotate; verify it separately.
            XCTAssertLessThan(window.frame.width, window.frame.height, "Verify the Duo cover in its supported portrait layout")
        default:
            XCTFail("Unexpected simulator model: \(simulatorModel). Layout acceptance must be explicit.")
        }
        // Required resume/checklist acceptance is identical on both destinations.
        XCTAssertEqual(step.value as? String, "Step 2")
        openChecklistIfNeeded(app, ingredient: ingredient)
        XCTAssertTrue((ingredient.value as? String)?.hasPrefix("Checked") == true)
        XCTAssertTrue((carriedIngredient.value as? String)?.hasPrefix("Checked") == true)
        screenshot(app, simulatorModel == "iPhone19,2"
            ? "11-cooking-landscape-after-resume" : "11-cooking-duo-cover-after-resume")
        if simulatorModel == "iPhone19,2" {
            XCUIDevice.shared.orientation = previousOrientation
        }
    }

    @MainActor
    private func isolatedApp(style: String) -> XCUIApplication {
        XCTAssertTrue(style == "Light" || style == "Dark", "Select an explicit native appearance")
        expectsDarkAppearance = style == "Dark"
        let previousAppearance = XCUIDevice.shared.appearance
        addTeardownBlock {
            await MainActor.run {
                XCUIDevice.shared.appearance = previousAppearance
            }
        }
        XCUIDevice.shared.appearance = expectsDarkAppearance ? .dark : .light
        let app = XCUIApplication()
        // New per-test state/cache; reuses only this session on relaunch.
        app.launchEnvironment["RECIPEWORKSHOP_UI_TEST_SESSION"] = UUID().uuidString
        return app
    }

    @MainActor
    private func openDraft(in app: XCUIApplication) {
        app.buttons["navigation.more"].tap()
        let write = app.buttons["navigation.write"]
        if write.waitForExistence(timeout: 2) {
            write.tap()
        } else {
            app.buttons["Contribute a recipe"].tap()
        }
    }

    @MainActor
    private func shelfControl(_ title: String, in app: XCUIApplication) -> XCUIElement {
        let symbol = ["Today": "sun.max", "Explore": "magnifyingglass", "Saved": "heart"][title] ?? title
        // Native navigation can be a bottom bar, rail or adaptive top controls.
        // A takeover's back button may be labeled Today, but is not a shelf tab.
        let predicate = NSPredicate(
            format: "(identifier == %@ OR label == %@) AND identifier != %@ AND identifier != %@",
            symbol, title, "recipe.close", "cooking.close"
        )
        return app.buttons.matching(predicate).firstMatch
    }

    @MainActor
    private func tapShelf(_ title: String, in app: XCUIApplication) {
        let control = shelfControl(title, in: app)
        XCTAssertTrue(control.waitForExistence(timeout: 5), "Expected adaptive \(title) navigation")
        XCTAssertTrue(control.isHittable, "\(title) navigation must be reachable")
        control.tap()
    }

    @MainActor
    private func chooseMeal(_ title: String, in app: XCUIApplication) {
        app.buttons["today.meal"].tap()
        let action = app.buttons["meal.\(title.lowercased())"]
        if action.waitForExistence(timeout: 2) {
            action.tap()
        } else {
            // Native menu implementations may expose only the visible label.
            let labeledAction = app.buttons[title]
            XCTAssertTrue(labeledAction.waitForExistence(timeout: 5))
            labeledAction.tap()
        }
    }

    @MainActor
    private func openChecklistIfNeeded(_ app: XCUIApplication, ingredient: XCUIElement) {
        if !ingredient.isHittable {
            let disclosure = app.buttons["cooking.checklist"]
            if disclosure.exists {
                reveal(disclosure, in: app)
                disclosure.tap()
            }
        }
        reveal(ingredient, in: app)
    }

    @MainActor
    private func dismissKeyboard(_ app: XCUIApplication) {
        let done = app.buttons["Done"].firstMatch
        if done.exists { done.tap() }
    }

    @MainActor
    private func reveal(_ element: XCUIElement, in app: XCUIApplication) {
        for _ in 0..<8 {
            if element.exists && element.isHittable { return }
            // On a wide screen, scroll the target pane rather than the divider
            // or the independent method/current-step pane.
            if element.exists, !element.identifier.isEmpty {
                let pane = app.scrollViews.containing(.any, identifier: element.identifier).firstMatch
                if pane.exists {
                    pane.swipeUp()
                    continue
                }
            }
            app.swipeUp()
        }
        XCTAssertTrue(element.exists && element.isHittable, "Expected a reachable native control: \(element)")
    }

    @MainActor
    private func screenshot(_ app: XCUIApplication, _ name: String) {
        // Read the native setting immediately before capture, not a launch
        // argument or screenshot name that could claim the wrong appearance.
        XCTAssertEqual(
            XCUIDevice.shared.appearance, expectsDarkAppearance ? .dark : .light,
            "The native appearance must match the intended screenshot color scheme"
        )
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
