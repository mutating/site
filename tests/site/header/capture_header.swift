// Stream only the visible header of the isolated Chrome process. A window-only
// SCContentFilter still showed the controls when the display lost them.
import AppKit
import ScreenCaptureKit

private let windowFrame = CGRect(x: 1180, y: 25, width: 1571, height: 1295)
private let header = CGRect(x: 1310, y: 125, width: 1296, height: 66)

private func stop(_ reason: String) -> Never {
    FileHandle.standardError.write(Data((reason + "\n").utf8))
    exit(2)
}

private final class Capture: NSObject, SCStreamOutput, SCStreamDelegate {
    let window: SCWindow

    init(_ window: SCWindow) {
        self.window = window
    }

    // Core Graphics lists windows front to back. Refuse overlapping windows
    // before consuming pixels, including ones appearing during the recording.
    func checkVisibility() {
        guard let windows = CGWindowListCopyWindowInfo(
            [.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID
        ) as? [[String: Any]] else { stop("Cannot verify window order") }
        for item in windows {
            guard let bounds = item[kCGWindowBounds as String] as? [String: Any],
                  let rect = CGRect(dictionaryRepresentation: bounds as CFDictionary)
            else { stop("Cannot verify window bounds") }
            if item[kCGWindowNumber as String] as? CGWindowID == window.windowID {
                guard rect == windowFrame,
                      item[kCGWindowOwnerPID as String] as? pid_t == window.owningApplication?.processID,
                      item[kCGWindowName as String] as? String == window.title
                else { stop("Chrome window moved or changed tabs") }
                return
            }
            // macOS's transparent Dock tracking surface spans the entire display.
            if item[kCGWindowOwnerName as String] as? String == "Dock",
               item[kCGWindowLayer as String] as? Int == 20,
               rect == CGDisplayBounds(CGMainDisplayID()) { continue }
            if !rect.intersection(header).isEmpty && (item[kCGWindowAlpha as String] as? Double ?? 1) > 0 {
                stop("Header is covered at \(rect.intersection(header))")
            }
        }
        stop("Test window is no longer visible")
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        stop(error.localizedDescription)
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer,
                of type: SCStreamOutputType) {
        checkVisibility()
        guard let info = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false)
                as? [[SCStreamFrameInfo: Any]],
              info.first?[.status] as? Int == SCFrameStatus.complete.rawValue,
              let pixels = sample.imageBuffer else { return }
        CVPixelBufferLockBaseAddress(pixels, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(pixels, .readOnly) }
        guard let data = CVPixelBufferGetBaseAddress(pixels),
              CVPixelBufferGetWidth(pixels) == Int(header.width),
              CVPixelBufferGetHeight(pixels) == Int(header.height)
        else { stop("Wrong header crop") }
        // A monotonic timestamp followed by tightly packed BGRA rows.
        var packet = withUnsafeBytes(of: sample.presentationTimeStamp.seconds) { Data($0) }
        let stride = CVPixelBufferGetBytesPerRow(pixels)
        for row in 0..<Int(header.height) {
            packet.append(data.advanced(by: row * stride).assumingMemoryBound(to: UInt8.self),
                          count: Int(header.width) * 4)
        }
        FileHandle.standardOutput.write(packet)
    }
}

@main struct HeaderCapture {
    static func main() async throws {
        _ = NSApplication.shared.setActivationPolicy(.prohibited)
        let content = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
        let pid = pid_t(CommandLine.arguments[1])!
        let windows = content.windows.filter {
            $0.owningApplication?.processID == pid && $0.frame == windowFrame
                && $0.title?.contains("Mutating Compute") == true && $0.windowLayer == 0
        }
        guard windows.count == 1,
              let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }),
              display.frame.contains(windowFrame), display.frame.origin == .zero,
              CGDisplayPixelsHigh(display.displayID) == Int(display.frame.height)
        else { stop("Need the test window on an unobstructed 1x main display") }

        let config = SCStreamConfiguration()
        config.sourceRect = header
        config.width = Int(header.width)
        config.height = Int(header.height)
        config.showsCursor = false
        config.pixelFormat = kCVPixelFormatType_32BGRA
        config.minimumFrameInterval = CMTime(value: 1, timescale: 120)
        config.queueDepth = 6
        let capture = Capture(windows[0])
        let filter = SCContentFilter(display: display, excludingWindows: [])
        let stream = SCStream(filter: filter, configuration: config, delegate: capture)
        let queue = DispatchQueue(label: "header", qos: .userInteractive)
        try stream.addStreamOutput(capture, type: .screen, sampleHandlerQueue: queue)
        capture.checkVisibility()
        try await stream.startCapture()
        // The pytest fixture owns the stream and stops it after the last trial.
        while getppid() != 1 {
            try await Task.sleep(nanoseconds: 1_000_000_000)
        }
        try await stream.stopCapture()
    }
}
