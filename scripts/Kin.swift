import AppKit

final class Kin: NSObject, NSApplicationDelegate {
    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    private let engine = Process()
    private let output = Pipe()
    private var url: URL?
    private var quitting = false
    private var buffer = ""
    private let folder = Bundle.main.bundleURL.deletingLastPathComponent()

    func applicationDidFinishLaunching(_ notification: Notification) {
        item.button?.title = "Kin…"
        let menu = NSMenu()
        menu.addItem(withTitle: "Open Kin", action: #selector(show), keyEquivalent: "o").target = self
        menu.addItem(.separator())
        menu.addItem(withTitle: "Quit Kin and end calls", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.menu = menu
        engine.currentDirectoryURL = folder
        engine.executableURL = folder.appendingPathComponent(".venv/bin/python")
        engine.arguments = ["-u", "-m", "engine.server"]
        engine.standardOutput = output
        engine.standardError = FileHandle.nullDevice
        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil; return }
            DispatchQueue.main.async { self?.handleOutput(String(decoding: data, as: UTF8.self)) }
        }
        engine.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async {
                guard let self else { return }
                if self.quitting { NSApp.reply(toApplicationShouldTerminate: true) }
                else { self.failed() }
            }
        }
        do { try engine.run() } catch { failed() }
    }

    private func handleOutput(_ string: String) {
        guard url == nil else { return }
        buffer += string
        while let end = buffer.firstIndex(of: "\n") {
            let line = String(buffer[..<end])
            buffer.removeSubrange(...end)
            guard line.hasPrefix("Ready  http://127.0.0.1:"),
                  let address = URL(string: String(line.dropFirst(7))) else { continue }
            url = address
            item.button?.title = "Kin"
            try? address.absoluteString.write(to: folder.appendingPathComponent(".runtime/last-origin"), atomically: true, encoding: .utf8)
            show()
        }
    }

    @objc func show() {
        guard let url else { return }
        let ws = NSWorkspace.shared
        if let chrome = ws.urlForApplication(withBundleIdentifier: "com.google.Chrome") {
            ws.open([url], withApplicationAt: chrome, configuration: NSWorkspace.OpenConfiguration(), completionHandler: nil)
        } else { ws.open(url) }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        show()
        return false
    }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if !engine.isRunning { return .terminateNow }
        quitting = true
        item.button?.title = "Kin…"
        engine.terminate()
        return .terminateLater
    }
    func failed() {
        let alert = NSAlert()
        alert.messageText = "Kin couldn’t start"
        alert.informativeText = "Keep Kin.app in its project folder with the language models. Run Setup.command there to repair the installation."
        alert.runModal()
        NSApp.terminate(nil)
    }
}
let app = NSApplication.shared
let delegate = Kin()
app.setActivationPolicy(.accessory)
app.delegate = delegate
app.run()
