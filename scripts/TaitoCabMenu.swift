import Cocoa
import Foundation

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var statusItem: NSStatusItem!
    private var menu: NSMenu!

    private var statusLineItem: NSMenuItem!
    private var profileLineItem: NSMenuItem!
    private var bridgeToggleItem: NSMenuItem!
    private var openWindowItem: NSMenuItem!
    private var copyTailscaleItem: NSMenuItem!
    private var launchAgentItem: NSMenuItem!
    private var checkUpdatesItem: NSMenuItem!

    private var backendProcess: Process?
    private var pollTimer: Timer?

    private var guiPort: Int = 8765
    private var projectDir: String = ""
    private var pythonBin: String = "/usr/bin/python3"
    private var logPath: String = ""

    private var isBridgeRunning: Bool = false
    private var tailscaleUrl: String = ""
    private var localUrl: String { "http://127.0.0.1:\(guiPort)" }
    private var appVersion: String = "0.2.0"
    private var launchAgentEnabled: Bool = false
    private var isQuitting: Bool = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        loadBundleConfiguration()

        // Single-instance check: if another Taito Cab Studio menu-bar instance is already running,
        // tell it to open the Studio window and exit cleanly.
        let bundleId = Bundle.main.bundleIdentifier ?? "com.taito.controlleradapter"
        let selfPid = ProcessInfo.processInfo.processIdentifier
        let existing = NSRunningApplication.runningApplications(withBundleIdentifier: bundleId)
            .filter { $0.processIdentifier != selfPid }
        if !existing.isEmpty {
            triggerOpenWindowOnExistingServer()
            NSApp.terminate(nil)
            return
        }

        setupStatusMenu()
        ensureOpenJoystickDriverRunning()
        ensureBackendRunningAndOpenWindow()

        pollTimer = Timer.scheduledTimer(
            timeInterval: 2.0,
            target: self,
            selector: #selector(onPollTimer),
            userInfo: nil,
            repeats: true
        )
        pollServerState()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        openStudioWindow(self)
        return false
    }

    private func loadBundleConfiguration() {
        let info = Bundle.main.infoDictionary ?? [:]
        if let pDir = info["TaitoProjectDir"] as? String, !pDir.isEmpty {
            projectDir = pDir
        }
        if let py = info["TaitoPythonBin"] as? String, !py.isEmpty {
            pythonBin = py
        }
        if let portNum = info["TaitoGuiPort"] as? Int, portNum > 0 {
            guiPort = portNum
        } else if let portStr = info["TaitoGuiPort"] as? String, let p = Int(portStr), p > 0 {
            guiPort = p
        }
        if let ver = info["CFBundleShortVersionString"] as? String, !ver.isEmpty {
            appVersion = ver
        }
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        logPath = "\(home)/Library/Logs/TaitoControllerAdapter/studio.log"

        // Re-validate python executable in case Homebrew updated symlinks
        if !FileManager.default.isExecutableFile(atPath: pythonBin) {
            for cand in ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"] {
                if FileManager.default.isExecutableFile(atPath: cand) {
                    pythonBin = cand
                    break
                }
            }
        }
    }

    private func setupStatusMenu() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            if let sym = NSImage(systemSymbolName: "tram.fill", accessibilityDescription: "Taito Cab Studio") {
                sym.isTemplate = true
                button.image = sym
            } else {
                button.title = "🚆"
            }
            button.toolTip = "Taito Cab Studio"
        }

        menu = NSMenu()
        statusLineItem = NSMenuItem(title: "● Taito Cab Studio · Starting…", action: nil, keyEquivalent: "")
        statusLineItem.isEnabled = false
        profileLineItem = NSMenuItem(title: "   Profile: Scanning…", action: nil, keyEquivalent: "")
        profileLineItem.isEnabled = false
        menu.addItem(statusLineItem)
        menu.addItem(profileLineItem)
        menu.addItem(NSMenuItem.separator())

        openWindowItem = NSMenuItem(
            title: "Open Taito Cab Studio Window",
            action: #selector(openStudioWindow(_:)),
            keyEquivalent: "o"
        )
        openWindowItem.target = self
        menu.addItem(openWindowItem)

        bridgeToggleItem = NSMenuItem(
            title: "Start Controller Bridge",
            action: #selector(toggleBridge(_:)),
            keyEquivalent: "b"
        )
        bridgeToggleItem.target = self
        menu.addItem(bridgeToggleItem)

        copyTailscaleItem = NSMenuItem(
            title: "Copy Studio URL (127.0.0.1)",
            action: #selector(copyBestUrl(_:)),
            keyEquivalent: "c"
        )
        copyTailscaleItem.target = self
        menu.addItem(copyTailscaleItem)

        launchAgentItem = NSMenuItem(
            title: "Launch in Background at Login",
            action: #selector(toggleLaunchAgent(_:)),
            keyEquivalent: ""
        )
        launchAgentItem.target = self
        menu.addItem(launchAgentItem)

        menu.addItem(NSMenuItem.separator())

        checkUpdatesItem = NSMenuItem(
            title: "Check for Updates (v\(appVersion))…",
            action: #selector(checkForUpdates(_:)),
            keyEquivalent: "u"
        )
        checkUpdatesItem.target = self
        menu.addItem(checkUpdatesItem)

        let logsItem = NSMenuItem(
            title: "View Logs…",
            action: #selector(openLogs(_:)),
            keyEquivalent: "l"
        )
        logsItem.target = self
        menu.addItem(logsItem)

        menu.addItem(NSMenuItem.separator())

        let quitItem = NSMenuItem(
            title: "Quit Taito Cab Studio",
            action: #selector(quitApp(_:)),
            keyEquivalent: "q"
        )
        quitItem.target = self
        menu.addItem(quitItem)

        statusItem.menu = menu
    }

    private func ensureOpenJoystickDriverRunning() {
        let running = NSWorkspace.shared.runningApplications.contains {
            $0.bundleIdentifier == "org.OpenJoystickDriver" || $0.localizedName == "OpenJoystickDriver"
        }
        if running { return }
        let ojdUrl = URL(fileURLWithPath: "/Applications/OpenJoystickDriver.app")
        if FileManager.default.fileExists(atPath: ojdUrl.path) {
            let cfg = NSWorkspace.OpenConfiguration()
            cfg.activates = false
            NSWorkspace.shared.openApplication(at: ojdUrl, configuration: cfg, completionHandler: nil)
        }
    }

    private func isServerAliveSync() -> Bool {
        guard let url = URL(string: "\(localUrl)/api/app/info") else { return false }
        let sem = DispatchSemaphore(value: 0)
        var ok = false
        var req = URLRequest(url: url)
        req.timeoutInterval = 0.8
        URLSession.shared.dataTask(with: req) { _, resp, _ in
            if let http = resp as? HTTPURLResponse, http.statusCode == 200 {
                ok = true
            }
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 1.0)
        return ok
    }

    private func ensureBackendRunningAndOpenWindow() {
        if isServerAliveSync() {
            openStudioWindow(self)
            return
        }

        guard !projectDir.isEmpty else { return }

        let logFileUrl = URL(fileURLWithPath: logPath)
        try? FileManager.default.createDirectory(
            at: logFileUrl.deletingLastPathComponent(),
            withIntermediateDirectories: true
        )
        if !FileManager.default.fileExists(atPath: logPath) {
            FileManager.default.createFile(atPath: logPath, contents: nil)
        }

        let proc = Process()
        proc.executableURL = URL(fileURLWithPath: pythonBin)
        proc.arguments = ["-m", "densha_shinkansen", "headless", "--gui-port", "\(guiPort)"]
        proc.currentDirectoryURL = URL(fileURLWithPath: projectDir)
        var env = ProcessInfo.processInfo.environment
        let srcPath = "\(projectDir)/src"
        if let existingPyPath = env["PYTHONPATH"], !existingPyPath.isEmpty {
            env["PYTHONPATH"] = "\(srcPath):\(existingPyPath)"
        } else {
            env["PYTHONPATH"] = srcPath
        }
        env["PYTHONUNBUFFERED"] = "1"
        proc.environment = env

        if let logHandle = try? FileHandle(forWritingTo: logFileUrl) {
            logHandle.seekToEndOfFile()
            proc.standardOutput = logHandle
            proc.standardError = logHandle
        }

        proc.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.backendProcess = nil
                if !self.isQuitting {
                    self.statusLineItem.title = "○ Taito Cab Studio · Stopped"
                }
            }
        }

        do {
            try proc.run()
            backendProcess = proc
        } catch {
            statusLineItem.title = "⚠ Failed to start Python backend"
            return
        }

        DispatchQueue.global(qos: .userInitiated).async {
            for _ in 0..<25 {
                if self.isServerAliveSync() {
                    DispatchQueue.main.async {
                        self.openStudioWindow(self)
                        self.pollServerState()
                    }
                    return
                }
                Thread.sleep(forTimeInterval: 0.2)
            }
        }
    }

    private func triggerOpenWindowOnExistingServer() {
        guard let url = URL(string: "\(localUrl)/api/app/open-window") else { return }
        let sem = DispatchSemaphore(value: 0)
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = Data("{}".utf8)
        req.timeoutInterval = 2.0
        URLSession.shared.dataTask(with: req) { _, _, _ in
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 2.2)
    }

    @objc private func onPollTimer() {
        pollServerState()
    }

    private func pollServerState() {
        guard let url = URL(string: "\(localUrl)/api/state") else { return }
        var req = URLRequest(url: url)
        req.timeoutInterval = 1.5
        URLSession.shared.dataTask(with: req) { [weak self] data, _, err in
            guard let self = self else { return }
            if err != nil || data == nil {
                DispatchQueue.main.async {
                    self.statusLineItem.title = "○ Taito Cab Studio · Offline"
                    self.bridgeToggleItem.title = "Start Controller Bridge"
                }
                return
            }
            guard let obj = try? JSONSerialization.jsonObject(with: data!) as? [String: Any],
                  let state = obj["state"] as? [String: Any],
                  let meta = obj["meta"] as? [String: Any] else {
                return
            }
            let running = (state["running"] as? Bool) ?? false
            let ctrl = (state["controller"] as? String) ?? "auto"
            let profileName = (state["profile_name"] as? String) ?? (state["profile_id"] as? String) ?? "Auto"
            let leds = state["leds"] as? [String: Any]
            let spd = (leds?["speedometer"] as? Int) ?? 0
            let ts = meta["tailscale"] as? [String: Any]
            let tsIp = (ts?["ip"] as? String) ?? ""
            let appMeta = meta["app"] as? [String: Any]
            let ver = (appMeta?["version"] as? String) ?? self.appVersion
            let laEnabled = (appMeta?["launch_agent_enabled"] as? Bool) ?? false
            if let lp = appMeta?["log_path"] as? String, !lp.isEmpty {
                self.logPath = lp
            }

            DispatchQueue.main.async {
                self.isBridgeRunning = running
                self.appVersion = ver
                self.launchAgentEnabled = laEnabled
                self.tailscaleUrl = tsIp.isEmpty ? "" : "http://\(tsIp):\(self.guiPort)"

                if running {
                    self.statusLineItem.title = "● Connected (\(ctrl)) · \(spd) km/h"
                    self.bridgeToggleItem.title = "Stop Controller Bridge"
                } else {
                    self.statusLineItem.title = "○ Bridge Idle · Ready"
                    self.bridgeToggleItem.title = "Start Controller Bridge"
                }
                self.profileLineItem.title = "   \(profileName)"
                self.copyTailscaleItem.title = self.tailscaleUrl.isEmpty
                    ? "Copy Local URL (127.0.0.1:\(self.guiPort))"
                    : "Copy Tailscale URL (\(tsIp))"
                self.launchAgentItem.state = laEnabled ? .on : .off
                self.checkUpdatesItem.title = "Check for Updates (v\(ver))…"
            }
        }.resume()
    }

    @objc private func openStudioWindow(_ sender: Any?) {
        guard let url = URL(string: "\(localUrl)/api/app/open-window") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = Data("{}".utf8)
        URLSession.shared.dataTask(with: req) { [weak self] _, resp, err in
            if err != nil || (resp as? HTTPURLResponse)?.statusCode != 200 {
                if let fallback = URL(string: self?.localUrl ?? "http://127.0.0.1:8765") {
                    DispatchQueue.main.async {
                        NSWorkspace.shared.open(fallback)
                    }
                }
            }
        }.resume()
    }

    @objc private func toggleBridge(_ sender: Any?) {
        let endpoint = isBridgeRunning ? "/api/stop" : "/api/start"
        guard let url = URL(string: "\(localUrl)\(endpoint)") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        if isBridgeRunning {
            req.httpBody = Data("{}".utf8)
        } else {
            req.httpBody = Data("{\"profile_id\":\"auto\",\"controller\":\"auto\",\"auto_follow\":true}".utf8)
        }
        URLSession.shared.dataTask(with: req) { [weak self] _, _, _ in
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                self?.pollServerState()
            }
        }.resume()
    }

    @objc private func copyBestUrl(_ sender: Any?) {
        let urlStr = tailscaleUrl.isEmpty ? localUrl : tailscaleUrl
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(urlStr, forType: .string)
    }

    @objc private func toggleLaunchAgent(_ sender: Any?) {
        guard let url = URL(string: "\(localUrl)/api/app/launch-agent") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let nextState = !launchAgentEnabled
        req.httpBody = Data("{\"enabled\":\(nextState ? "true" : "false")}".utf8)
        URLSession.shared.dataTask(with: req) { [weak self] _, _, _ in
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                self?.pollServerState()
            }
        }.resume()
    }

    @objc private func checkForUpdates(_ sender: Any?) {
        guard let url = URL(string: "\(localUrl)/api/app/update-check") else { return }
        URLSession.shared.dataTask(with: url) { [weak self] data, _, err in
            guard let self = self else { return }
            DispatchQueue.main.async {
                let alert = NSAlert()
                if err != nil || data == nil {
                    alert.messageText = "Update Check Failed"
                    alert.informativeText = "Make sure the Taito Cab Studio server is running and connected to the internet."
                    alert.runModal()
                    return
                }
                guard let obj = try? JSONSerialization.jsonObject(with: data!) as? [String: Any] else { return }
                let ok = (obj["ok"] as? Bool) ?? false
                let cur = (obj["current_version"] as? String) ?? self.appVersion
                let latest = (obj["latest_version"] as? String) ?? cur
                let avail = (obj["update_available"] as? Bool) ?? false
                let canInstall = (obj["can_self_update"] as? Bool) ?? false
                let releaseUrl = (obj["release_url"] as? String) ?? "https://github.com/mbs1978/taito-controller-adapter/releases"

                if !ok {
                    alert.messageText = "Update Check Failed"
                    alert.informativeText = (obj["error"] as? String) ?? "Unknown network error."
                    alert.runModal()
                } else if avail && canInstall {
                    alert.messageText = "Taito Cab Studio v\(latest) Available"
                    alert.informativeText = "You are currently running v\(cur). Install v\(latest) from GitHub Releases and restart?"
                    alert.addButton(withTitle: "Install & Restart")
                    alert.addButton(withTitle: "Open Release Page")
                    alert.addButton(withTitle: "Later")
                    let choice = alert.runModal()
                    if choice == .alertFirstButtonReturn {
                        self.triggerSelfUpdate()
                    } else if choice == .alertSecondButtonReturn, let rurl = URL(string: releaseUrl) {
                        NSWorkspace.shared.open(rurl)
                    }
                } else if avail {
                    alert.messageText = "Update v\(latest) Available"
                    alert.informativeText = "A newer release (v\(latest)) is available on GitHub (current: v\(cur))."
                    alert.addButton(withTitle: "Open Release Page")
                    alert.addButton(withTitle: "OK")
                    if alert.runModal() == .alertFirstButtonReturn, let rurl = URL(string: releaseUrl) {
                        NSWorkspace.shared.open(rurl)
                    }
                } else {
                    alert.messageText = "Taito Cab Studio is Up to Date"
                    alert.informativeText = "Version v\(cur) is the latest release on GitHub."
                    alert.runModal()
                }
            }
        }.resume()
    }

    private func triggerSelfUpdate() {
        guard let url = URL(string: "\(localUrl)/api/app/update-install") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = Data("{}".utf8)
        statusLineItem.title = "⟳ Installing Update…"
        URLSession.shared.dataTask(with: req) { [weak self] _, _, _ in
            DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
                self?.pollServerState()
            }
        }.resume()
    }

    @objc private func openLogs(_ sender: Any?) {
        let url = URL(fileURLWithPath: logPath)
        if FileManager.default.fileExists(atPath: logPath) {
            NSWorkspace.shared.open(url)
        } else {
            let alert = NSAlert()
            alert.messageText = "No Log File Yet"
            alert.informativeText = "Logs will be written to:\n\(logPath)"
            alert.runModal()
        }
    }

    @objc private func quitApp(_ sender: Any?) {
        isQuitting = true
        pollTimer?.invalidate()
        let sem = DispatchSemaphore(value: 0)
        if let url = URL(string: "\(localUrl)/api/app/shutdown") {
            var req = URLRequest(url: url)
            req.httpMethod = "POST"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = Data("{}".utf8)
            req.timeoutInterval = 1.5
            URLSession.shared.dataTask(with: req) { _, _, _ in
                sem.signal()
            }.resume()
            _ = sem.wait(timeout: .now() + 1.5)
        }
        if let proc = backendProcess, proc.isRunning {
            proc.terminate()
        }
        NSApp.terminate(nil)
    }
}

@main
struct TaitoCabStudioMain {
    static func main() {
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        let delegate = AppDelegate()
        app.delegate = delegate
        app.run()
    }
}
