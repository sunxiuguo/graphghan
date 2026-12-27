import XCTest

final class Tour: XCTestCase {
    let app = XCUIApplication(bundleIdentifier: "com.tylervick.graphghan")
    let out = URL(fileURLWithPath: ProcessInfo.processInfo.environment["LOOK_OUT"]!)

    func shot(_ name: String) {
        sleep(2)
        try? XCUIScreen.main.screenshot().pngRepresentation.write(to: out.appendingPathComponent(name + ".png"))
        print("SHOT \(name)")
    }

    func need(_ e: XCUIElement, _ what: String, _ t: TimeInterval = 20) -> Bool {
        if e.waitForExistence(timeout: t) { return true }
        shot("missing-\(what)")
        print("MISSING \(what)\n\(app.debugDescription)")
        XCTFail("missing \(what)")
        return false
    }

    func testTour() {
        continueAfterFailure = true
        XCUIDevice.shared.orientation = .portrait
        if ProcessInfo.processInfo.environment["LOOK_OPEN"] == "1" {
            MainActor.assumeIsolated {
                if let hinge = XCUIDevice.shared.hinge { hinge.angle = .pi; print("HINGE \(hinge.angle)") } else { print("NO HINGE") }
            }
            sleep(3)
        }
        app.launch()
        let pattern = app.staticTexts["Craigh na Dun Blanket"].firstMatch
        guard need(pattern, "pattern", 60) else { return }
        shot("01-patterns")
        pattern.tap()
        sleep(6)
        shot("02-detail")
        let start = app.buttons["Start project"].firstMatch
        for _ in 0..<12 where !(start.exists && start.isHittable) { app.swipeUp() }
        app.swipeUp()
        shot("03-detail-bottom")
        guard need(start, "start-project") else { return }
        start.tap()
        shot("04-start-sheet")
        let go = app.buttons["Start"].firstMatch
        guard need(go, "start") else { return }
        go.tap()
        sleep(6)
        shot("05-projects")
        let row = app.staticTexts.matching(NSPredicate(format: "label CONTAINS 'Row 1 of 184'")).firstMatch
        if row.exists { row.tap() } else { app.staticTexts["Craigh na Dun Blanket"].firstMatch.tap() }
        sleep(3)
        shot("06-project")
        let work = app.buttons["Work"].firstMatch
        for _ in 0..<6 where !(work.exists && work.isHittable) { app.swipeUp() }
        guard need(work, "work") else { return }
        work.tap()
        sleep(3)
        let allow = XCUIApplication(bundleIdentifier: "com.apple.springboard").buttons["Allow"]
        if allow.waitForExistence(timeout: 3) { shot("06b-prompt"); allow.tap() }
        shot("07-work")
        let panel = app.buttons.matching(NSPredicate(format: "label CONTAINS 'next ten'")).firstMatch
        if need(panel, "advance") { panel.tap(); panel.tap() }
        shot("08-work-20")
        XCUIDevice.shared.orientation = .landscapeLeft
        shot("09-work-landscape")
        XCUIDevice.shared.orientation = .portrait
        sleep(2)
        let ahead = app.buttons.matching(NSPredicate(format: "label CONTAINS[c] 'ahead' OR label CONTAINS[c] 'whole'")).firstMatch
        if ahead.exists { ahead.tap(); shot("13-ahead") }
        if let back = Optional(app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Back to'")).firstMatch), back.exists { back.tap() }
        let close = app.buttons["Close"].firstMatch
        print("CLOSE frame \(close.frame) window \(app.windows.firstMatch.frame) hittable \(close.isHittable)")
        close.tap()
        sleep(2)
        shot("14-closed")
        if app.buttons["Close"].firstMatch.exists { XCTFail("Close did nothing"); print("MISSING close did nothing") }
        print("TREE\n\(app.debugDescription)")
    }
}
