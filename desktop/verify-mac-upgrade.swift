import AppKit
import Foundation
import XCTest
import XCUIAutomation

/// The driver runs in a fresh macOS runner, outside both packaged applications.
/// Only the built-in public Bybit example is opened. No production data is used.
final class DesktopUpgradeTests: XCTestCase {
    private let store = URL(fileURLWithPath: "__APP_STORE_FOR_DRIVER__", isDirectory: true)
    private let bundleID = "com.anticsdecoded.clearsign"
    private let files = FileManager.default

    struct Mismatch: Error, CustomStringConvertible {
        let description: String
        init(_ message: String) { description = message }
    }

    @MainActor private func require(_ condition: Bool, _ message: String) throws {
        if !condition { throw Mismatch(message) }
    }

    @MainActor private func until(_ message: String, _ test: () -> Bool) throws {
        let deadline = Date().addingTimeInterval(15)
        while !test() {
            if Date() >= deadline { throw Mismatch(message) }
            RunLoop.current.run(until: Date().addingTimeInterval(0.2))
        }
    }

    @MainActor private func runApp(_ name: String, _ stage: String,
                                   _ body: (XCUIApplication) throws -> Void) throws {
        let url = store.appendingPathComponent("Applications/\(name).app")
        try require(files.fileExists(atPath: url.path), "Missing application")
        try require(NSRunningApplication.runningApplications(withBundleIdentifier: bundleID).isEmpty,
                    "Unexpected running application")
        let app = XCUIApplication(url: url)
        app.launch()
        try require(app.wait(for: .runningForeground, timeout: 22), "Failed to launch")
        let running = NSRunningApplication.runningApplications(withBundleIdentifier: bundleID)
        try require(running.count == 1 && running.first?.bundleURL?.resolvingSymlinksInPath().path ==
                    url.resolvingSymlinksInPath().path, "Unexpected app path")
        let established = try XCTUnwrap(running.first)
        do {
            try require(app.windows.firstMatch.waitForExistence(timeout: 12), "Missing app window")
            func measureWindow(_ when: String) throws -> Bool {
                guard name == "Taldoko" else { return true }
                let frame = app.windows.firstMatch.frame
                // XCTest uses the top left as its origin. Convert the visible screen rectangle.
                let screen = try XCTUnwrap(NSScreen.screens.first)
                let available = screen.visibleFrame
                let workArea = CGRect(x: available.minX, y: screen.frame.maxY - available.maxY,
                                      width: available.width, height: available.height)
                print("Taldoko QA: window", when, frame, "work area", workArea)
                return frame.width >= 360 && frame.height >= 360 &&
                    workArea.insetBy(dx: -2, dy: -2).contains(frame)
            }
            _ = try measureWindow("launch")
            try until("No built-in example") { self.contains(app, "DO NOT SIGN") }
            print("Taldoko QA: \(stage) reached the built-in public review")
            // A newly opened window can still be resizing before WebKit has even painted.
            // Require a sustained fit with the public review visible and verify it again after use.
            var framesInBounds = 0
            for _ in 0..<12 {
                RunLoop.current.run(until: Date().addingTimeInterval(0.25))
                framesInBounds = try measureWindow("loaded") ? framesInBounds + 1 : 0
                if framesInBounds >= 3 { break }
            }
            try require(framesInBounds >= 3, "Window does not settle inside the work area")
            try body(app)
            let fits = try measureWindow("after interaction")
            try require(fits, "Window extends outside the visible work area after use")
        } catch {
            if let root = try? app.windows.firstMatch.snapshot() {
                let rows = collect(root)
                for t in rows.buttons.prefix(18) { print("Taldoko QA: button", t.prefix(80)) }
                print("Taldoko QA: text", rows.text.prefix(450))
            }
            throw error
        }
        RunLoop.current.run(until: Date().addingTimeInterval(2))
        try require(holdsSession(app, established), "Previous app changed before close")
        app.activate()
        app.typeKey("q", modifierFlags: [.command])
        try require(app.wait(for: .notRunning, timeout: 22), "Did not close")
        try until("Previous app still running") {
            NSRunningApplication.runningApplications(withBundleIdentifier: self.bundleID).isEmpty
        }
        print("Taldoko QA: \(stage) closed normally")
    }

    @MainActor private func holdsSession(_ app: XCUIApplication, _ established: NSRunningApplication) -> Bool {
        !established.isTerminated && app.state == .runningForeground
    }

    struct Labels {
        var text = ""
        var buttons = [String]()
    }

    @MainActor private func collect(_ item: any XCUIElementSnapshot) -> Labels {
        switch item.elementType {
        case .textView, .textField, .secureTextField, .menuBar, .menu:
            return Labels()
        default: break
        }
        let values = [item.label, item.title, item.value as? String ?? "", item.identifier]
        var result = Labels(text: values.filter { !$0.isEmpty }.joined(separator: " "))
        for part in item.children {
            let fragment = collect(part)
            result.text += " " + fragment.text
            result.buttons.append(contentsOf: fragment.buttons)
        }
        if item.elementType == .button { result.buttons.append(result.text) }
        return result
    }

    @MainActor private func contains(_ app: XCUIApplication, _ text: String) -> Bool {
        guard let root = try? app.windows.firstMatch.snapshot() else { return false }
        return collect(root).text.localizedCaseInsensitiveContains(text)
    }

    @MainActor private func press(_ app: XCUIApplication, _ name: String, _ alternate: String) throws {
        let p = NSPredicate(format: "label ==[c] %@ OR title ==[c] %@ OR identifier == %@ OR label ==[c] %@ OR title ==[c] %@",
                            name, name, alternate, alternate, alternate)
        let item = app.windows.firstMatch.descendants(matching: .button).matching(p).firstMatch
        try require(item.waitForExistence(timeout: 9), "Missing \(name)")
        // WebKit can expose a button in a scrollable column before it is in view.
        // Scroll in that column. Click only the identified control once it is hittable.
        let window = app.windows.firstMatch
        for _ in 0..<6 {
            if item.isHittable { break }
            let rect = window.frame
            let target = item.frame
            try require(rect.width > 0 && rect.height > 0 && target.width > 0,
                        "Missing geometry for \(name)")
            let x = min(max((target.midX - rect.minX) / rect.width, 0.08), 0.92)
            let y: CGFloat = target.midY >= rect.midY ? 0.79 : 0.37
            let spot = window.coordinate(withNormalizedOffset: CGVector(dx: x, dy: y))
            let amount: CGFloat = target.midY >= rect.midY ? -145 : 145
            print("Taldoko QA: scroll column for", name, rect, target)
            spot.scroll(byDeltaX: 0, deltaY: amount)
            RunLoop.current.run(until: Date().addingTimeInterval(0.45))
        }
        try require(item.isHittable, "Could not bring \(name) into view")
        item.click()
    }

    @MainActor private func previous(_ app: XCUIApplication) -> Int {
        guard let root = try? app.windows.firstMatch.snapshot() else { return -1 }
        return collect(root).buttons.filter {
            $0.lowercased().contains("0x1db92e2e") || $0.split(whereSeparator: { $0.isWhitespace })
                .joined(separator: " ").lowercased().contains("nonce 71")
        }.count
    }

    @MainActor private func checkStore() throws {
        continueAfterFailure = false
        try require(store.path.hasSuffix("/taldoko-disposable-qa") &&
                    files.fileExists(atPath: store.appendingPathComponent("public-examples-only").path),
                    "Not a disposable QA run")
    }

    @MainActor func testSeed() throws {
        try checkStore()
        try runApp("ClearSign", "seed") { app in
            try until("Fresh profile should show one automatic example") { self.previous(app) == 1 }
            try press(app, "Switch between light and dark", "Theme")
            try press(app, "Load example", "load-example")
            try until("Two historical reviews expected") { self.previous(app) == 2 }
        }
        print("Taldoko QA: two public reviews seeded")
    }

    @MainActor func testAdopt() throws {
        try checkStore()
        let notice = "An earlier version saved review data"
        try runApp("Taldoko", "upgrade") { app in
            try until("Missing previous history notice") { self.contains(app, notice) }
            try require(previous(app) == 2, "Both old reviews must survive")
            try press(app, "Load example", "load-example")
            try until("No new session history") { self.contains(app, "Bybit example") }
            try require(previous(app) == 2, "Lost old reviews during the new review")
        }
        try runApp("Taldoko", "restart") { app in
            try require(contains(app, notice) && previous(app) == 2 && !contains(app, "Bybit example"),
                        "New reviews should be memory-only")
            try press(app, "Forget history", "forget")
            try until("Old history still visible") { self.previous(app) == 0 && !self.contains(app, notice) }
            try require(contains(app, "DO NOT SIGN"), "The active review should stay visible")
            try press(app, "Load example", "load-example")
            try until("New review missing after forgetting") { self.contains(app, "Bybit example") }
        }
        try runApp("Taldoko", "reopen") { app in
            try require(!contains(app, notice) && previous(app) == 0 && !contains(app, "Bybit example"),
                        "Forgotten reviews or session reviews returned")
        }
        print("Taldoko QA: adoption, session-only history, Forget and reopen passed")
    }

    @MainActor func testRollback() throws {
        try checkStore()
        try runApp("ClearSign", "rollback") { app in
            try until("Expected only one automatic example in old version") { self.previous(app) == 1 }
        }
        print("Taldoko QA: only the initial example appeared on rollback")
    }
}
