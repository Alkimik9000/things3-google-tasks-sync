import Cocoa
import Darwin

let openNotification = Notification.Name("com.things3googlesync.open")
let bundleIdentifier = "com.things3googlesync.app"

final class DockApp: NSObject, NSApplicationDelegate {
    var serverProcess: Process?
    var entryURL: URL?
    var announced: Bool = false
    var starting: Bool = false
    var lockHandle: FileHandle?
    var failureShown: Bool = false
    var errorText: String = ""

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        DistributedNotificationCenter.default().addObserver(
            forName: openNotification, object: nil, queue: .main
        ) { _ in
            self.openControlCenter()
        }
        NSApp.activate(ignoringOtherApps: true)
        openControlCenter()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        openControlCenter()
        return false
    }

    func applicationWillTerminate(_ notification: Notification) {
        failureShown = true
        announced = true
        stopOwnedServer()
    }

    // ---- menu ------------------------------------------------------------------

    func buildMenu() {
        let menuBar = NSMenu()
        let appItem = NSMenuItem()
        menuBar.addItem(appItem)
        NSApp.mainMenu = menuBar
        let appMenu = NSMenu()
        appMenu.addItem(NSMenuItem(title: "About Things Sync", action: #selector(showAbout(_:)), keyEquivalent: ""))
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(NSMenuItem(title: "Open Control Center", action: #selector(openFromMenu(_:)), keyEquivalent: "o"))
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(NSMenuItem(title: "Quit Things Sync", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"))
        appItem.submenu = appMenu
    }

    @objc func showAbout(_ sender: Any?) {
        NSApp.orderFrontStandardAboutPanel(options: [
            NSApplication.AboutPanelOptionKey.applicationName: "Things Sync",
            NSApplication.AboutPanelOptionKey.applicationVersion: "2.0.0",
            NSApplication.AboutPanelOptionKey.credits: NSAttributedString(
                string: "Mirrors Things 3 to Google Tasks. The control center opens in your browser."
            ),
        ])
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc func openFromMenu(_ sender: Any?) {
        openControlCenter()
    }

    // ---- what a click does -----------------------------------------------------

    func openControlCenter() {
        if serverIsUp() {
            adoptOwnedServer()
            if let url = controlCenterURL() {
                NSWorkspace.shared.open(url)
            }
            return
        }
        startServer()
    }

    func startServer() {
        if starting {
            return
        }
        guard let config = loadConfig() else {
            fail("This copy of Things Sync is missing its launch settings. Run install-app again from the project folder.")
            return
        }
        let python = URL(fileURLWithPath: config.python)
        if !FileManager.default.isExecutableFile(atPath: python.path) {
            fail("The Python environment was not found at " + python.path + ". Run install-app again from the project folder.")
            return
        }
        starting = true
        announced = false
        let process = Process()
        process.executableURL = python
        process.arguments = ["-m", "things_sync", "serve", "--no-browser", "--announce"]
        process.currentDirectoryURL = URL(fileURLWithPath: config.workdir)
        var environment = ProcessInfo.processInfo.environment
        environment["PYTHONUNBUFFERED"] = "1"
        process.environment = environment
        let output = Pipe()
        let errors = Pipe()
        process.standardOutput = output
        process.standardError = errors
        process.terminationHandler = { ended in
            DispatchQueue.main.async {
                self.starting = false
                if self.serverProcess === ended {
                    self.serverProcess = nil
                }
                if !self.announced && !self.failureShown {
                    self.fail(self.failureText(ended.terminationStatus))
                }
            }
        }
        drain(output.fileHandleForReading, captureLines: true)
        drain(errors.fileHandleForReading, captureLines: false)
        do {
            try process.run()
        } catch {
            starting = false
            fail("Could not start the control center (" + error.localizedDescription + ").")
            return
        }
        serverProcess = process
        rememberPid(process.processIdentifier)
        DispatchQueue.main.asyncAfter(deadline: .now() + 30) {
            if !self.announced && self.serverProcess === process {
                self.fail("The control center did not start in time.")
            }
        }
    }

    func drain(_ handle: FileHandle, captureLines: Bool) {
        var pending = Data()
        handle.readabilityHandler = { source in
            let chunk = source.availableData
            if chunk.isEmpty {
                source.readabilityHandler = nil
                return
            }
            if !captureLines {
                if let text = String(data: chunk, encoding: .utf8) {
                    DispatchQueue.main.async {
                        self.errorText += text
                    }
                }
                return
            }
            pending.append(chunk)
            while let newline = pending.firstIndex(of: 10) {
                let line = pending.subdata(in: pending.startIndex..<newline)
                pending.removeSubrange(pending.startIndex...newline)
                guard let text = String(data: line, encoding: .utf8) else { continue }
                DispatchQueue.main.async {
                    self.acceptURL(text)
                }
            }
        }
    }

    func acceptURL(_ line: String) {
        let trimmed = line.trimmingCharacters(in: .whitespacesAndNewlines)
        if announced || !trimmed.hasPrefix("http://127.0.0.1:") {
            return
        }
        guard let url = URL(string: trimmed) else { return }
        announced = true
        starting = false
        entryURL = url
        NSWorkspace.shared.open(url)
    }

    func failureText(_ status: Int32) -> String {
        let detail = errorText.trimmingCharacters(in: .whitespacesAndNewlines)
        if detail.isEmpty {
            return "The control center stopped before it was ready (exit " + String(status) + ")."
        }
        return detail
    }

    func fail(_ message: String) {
        if failureShown {
            return
        }
        failureShown = true
        let alert = NSAlert()
        alert.messageText = "Things Sync could not open"
        alert.informativeText = message
        alert.alertStyle = .warning
        alert.addButton(withTitle: "Quit")
        alert.runModal()
        NSApp.terminate(nil)
    }

    // ---- the server this app started ------------------------------------------

    func stopOwnedServer() {
        let pid = ownedPid()
        serverProcess = nil
        clearPid()
        if pid <= 0 || kill(pid, 0) != 0 {
            return
        }
        kill(pid, SIGINT)
        for _ in 0..<30 {
            if kill(pid, 0) != 0 {
                return
            }
            usleep(100_000)
        }
        kill(pid, SIGTERM)
    }

    func adoptOwnedServer() {
        let pid = ownedPid()
        if pid > 0 && kill(pid, 0) == 0 {
            return
        }
        clearPid()
    }

    func rememberPid(_ pid: pid_t) {
        try? FileManager.default.createDirectory(at: supportDir(), withIntermediateDirectories: true)
        try? String(pid).write(to: supportDir().appendingPathComponent("server.pid"), atomically: true, encoding: .utf8)
    }

    func ownedPid() -> pid_t {
        let file = supportDir().appendingPathComponent("server.pid")
        guard let text = try? String(contentsOf: file, encoding: .utf8) else { return 0 }
        return pid_t(text.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0
    }

    func clearPid() {
        try? FileManager.default.removeItem(at: supportDir().appendingPathComponent("server.pid"))
    }

    // ---- where the control center is ------------------------------------------

    func serverIsUp() -> Bool {
        guard let token = readToken(), let url = URL(string: "http://127.0.0.1:" + String(readPort()) + "/api/ping") else {
            return false
        }
        var request = URLRequest(url: url, timeoutInterval: 2)
        request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        let gate = DispatchSemaphore(value: 0)
        var up = false
        URLSession.shared.dataTask(with: request) { data, response, _ in
            let http = response as? HTTPURLResponse
            let body = data.flatMap { String(data: $0, encoding: .utf8) } ?? ""
            up = http?.statusCode == 200 && body.contains("things-sync")
            gate.signal()
        }.resume()
        _ = gate.wait(timeout: .now() + 3)
        return up
    }

    func controlCenterURL() -> URL? {
        if let entryURL {
            return entryURL
        }
        guard let token = readToken() else { return nil }
        return URL(string: "http://127.0.0.1:" + String(readPort()) + "/?token=" + token)
    }

    func readToken() -> String? {
        let file = supportDir().appendingPathComponent("session_token")
        guard let text = try? String(contentsOf: file, encoding: .utf8) else { return nil }
        let token = text.trimmingCharacters(in: .whitespacesAndNewlines)
        return token.count >= 32 ? token : nil
    }

    func readPort() -> Int {
        let file = supportDir().appendingPathComponent("config.json")
        guard let data = try? Data(contentsOf: file),
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let port = object["server_port"] as? Int, port > 0 else {
            return 8765
        }
        return port
    }

    func supportDir() -> URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        return base.appendingPathComponent("Things3GoogleSync", isDirectory: true)
    }

    func loadConfig() -> (python: String, workdir: String)? {
        guard let file = Bundle.main.url(forResource: "launch", withExtension: "json"),
              let data = try? Data(contentsOf: file),
              let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let python = object["python"] as? String,
              let workdir = object["workdir"] as? String else {
            return nil
        }
        return (python, workdir)
    }
}

// A second launch is handed to the copy already running, which opens the control center.
func handOffToRunningCopy() -> Bool {
    let others = NSRunningApplication.runningApplications(withBundleIdentifier: bundleIdentifier)
        .filter { $0.processIdentifier != ProcessInfo.processInfo.processIdentifier }
    if others.isEmpty {
        return false
    }
    DistributedNotificationCenter.default().postNotificationName(openNotification, object: nil, userInfo: nil, deliverImmediately: true)
    others[0].activate(options: [.activateIgnoringOtherApps])
    return true
}

func holdSingleInstanceLock() -> Bool {
    let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("Things3GoogleSync", isDirectory: true)
    try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
    let path = base.appendingPathComponent("dock.lock").path
    let descriptor = open(path, O_CREAT | O_RDWR, 0o600)
    if descriptor < 0 {
        return true
    }
    if flock(descriptor, LOCK_EX | LOCK_NB) != 0 {
        close(descriptor)
        return false
    }
    return true
}

if handOffToRunningCopy() {
    exit(0)
}
if !holdSingleInstanceLock() {
    DistributedNotificationCenter.default().postNotificationName(openNotification, object: nil, userInfo: nil, deliverImmediately: true)
    exit(0)
}

let dockApp = DockApp()
let application = NSApplication.shared
application.setActivationPolicy(.regular)
application.delegate = dockApp
application.run()
