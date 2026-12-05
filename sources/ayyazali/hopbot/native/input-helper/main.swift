// hopbot-input: a long-running helper that performs mouse and keyboard input for
// HopBot's computer-use tools. It reads one JSON request per line on stdin and
// writes one JSON response per line on stdout. Coordinates are global display
// points with the origin at the top-left of the main display.

import ApplicationServices
import Foundation

let keyCodes: [String: CGKeyCode] = [
    "a": 0x00, "s": 0x01, "d": 0x02, "f": 0x03, "h": 0x04, "g": 0x05, "z": 0x06, "x": 0x07,
    "c": 0x08, "v": 0x09, "b": 0x0B, "q": 0x0C, "w": 0x0D, "e": 0x0E, "r": 0x0F, "y": 0x10,
    "t": 0x11, "1": 0x12, "2": 0x13, "3": 0x14, "4": 0x15, "6": 0x16, "5": 0x17, "=": 0x18,
    "9": 0x19, "7": 0x1A, "-": 0x1B, "8": 0x1C, "0": 0x1D, "]": 0x1E, "o": 0x1F, "u": 0x20,
    "[": 0x21, "i": 0x22, "p": 0x23, "l": 0x25, "j": 0x26, "'": 0x27, "k": 0x28, ";": 0x29,
    "\\": 0x2A, ",": 0x2B, "/": 0x2C, "n": 0x2D, "m": 0x2E, ".": 0x2F, "`": 0x32,
    "return": 0x24, "enter": 0x24, "kp_enter": 0x4C, "tab": 0x30, "space": 0x31,
    "backspace": 0x33, "delete": 0x75, "escape": 0x35, "esc": 0x35,
    "left": 0x7B, "right": 0x7C, "down": 0x7D, "up": 0x7E,
    "home": 0x73, "end": 0x77, "page_up": 0x74, "pageup": 0x74, "prior": 0x74,
    "page_down": 0x79, "pagedown": 0x79, "next": 0x79,
    "f1": 0x7A, "f2": 0x78, "f3": 0x63, "f4": 0x76, "f5": 0x60, "f6": 0x61, "f7": 0x62,
    "f8": 0x64, "f9": 0x65, "f10": 0x6D, "f11": 0x67, "f12": 0x6F,
    "minus": 0x1B, "equal": 0x18, "comma": 0x2B, "period": 0x2F, "slash": 0x2C,
    "semicolon": 0x29, "apostrophe": 0x27, "grave": 0x32, "backslash": 0x2A,
    "bracketleft": 0x21, "bracketright": 0x1E,
    "volumeup": 0x48, "volumedown": 0x49, "mute": 0x4A,
]

let modifierFlags: [String: CGEventFlags] = [
    "shift": .maskShift, "ctrl": .maskControl, "control": .maskControl,
    "alt": .maskAlternate, "option": .maskAlternate, "opt": .maskAlternate,
    "super": .maskCommand, "cmd": .maskCommand, "command": .maskCommand, "meta": .maskCommand,
    "win": .maskCommand, "fn": .maskSecondaryFn,
]

let modifierKeyCodes: [String: CGKeyCode] = [
    "shift": 0x38, "ctrl": 0x3B, "control": 0x3B, "alt": 0x3A, "option": 0x3A, "opt": 0x3A,
    "super": 0x37, "cmd": 0x37, "command": 0x37, "meta": 0x37, "win": 0x37, "fn": 0x3F,
]

struct HelperError: Error { let message: String }

func normalize(_ name: String) -> String {
    name.trimmingCharacters(in: .whitespaces).lowercased()
}

func parseFlags(_ text: String?) throws -> CGEventFlags {
    guard let text = text, !text.isEmpty else { return [] }
    var flags: CGEventFlags = []
    for part in text.split(separator: "+") {
        guard let flag = modifierFlags[normalize(String(part))] else {
            throw HelperError(message: "unknown modifier: \(part)")
        }
        flags.insert(flag)
    }
    return flags
}

/// Splits a combo such as "ctrl+shift+t" into modifier flags and one main key.
func parseCombo(_ combo: String) throws -> (CGEventFlags, CGKeyCode?) {
    var parts = combo.split(separator: "+", omittingEmptySubsequences: false).map { normalize(String($0)) }
    // "ctrl++" splits into ["ctrl", "", ""]: the key itself is "+", which is shift+"=".
    var flags: CGEventFlags = []
    if parts.count >= 2 && parts.last == "" {
        parts.removeLast(2)
        parts.append("=")
        flags.insert(.maskShift)
    }
    guard let keyName = parts.popLast(), !keyName.isEmpty else { throw HelperError(message: "empty key combo") }
    for name in parts {
        guard let flag = modifierFlags[name] else { throw HelperError(message: "unknown modifier: \(name)") }
        flags.insert(flag)
    }
    if let code = keyCodes[keyName] ?? modifierKeyCodes[keyName] {
        return (flags, code)
    }
    throw HelperError(message: "unknown key: \(keyName)")
}

func point(_ value: Any?) throws -> CGPoint {
    guard let pair = value as? [Any], pair.count == 2,
          let x = (pair[0] as? NSNumber)?.doubleValue, let y = (pair[1] as? NSNumber)?.doubleValue
    else { throw HelperError(message: "expected [x, y] coordinate") }
    return CGPoint(x: x, y: y)
}

func currentLocation() -> CGPoint {
    CGEvent(source: nil)?.location ?? .zero
}

let source = CGEventSource(stateID: .hidSystemState)
var leftButtonDown = false

func postMouse(_ type: CGEventType, at location: CGPoint, button: CGMouseButton, flags: CGEventFlags = [], clickState: Int64 = 1) {
    guard let event = CGEvent(mouseEventSource: source, mouseType: type, mouseCursorPosition: location, mouseButton: button) else { return }
    event.flags = flags
    event.setIntegerValueField(.mouseEventClickState, value: clickState)
    event.post(tap: .cghidEventTap)
}

func move(to location: CGPoint) {
    let type: CGEventType = leftButtonDown ? .leftMouseDragged : .mouseMoved
    postMouse(type, at: location, button: .left)
    usleep(15_000)
}

func click(button: String, count: Int, at location: CGPoint?, flags: CGEventFlags) {
    let target = location ?? currentLocation()
    if location != nil { move(to: target) }
    let (down, up, mouseButton): (CGEventType, CGEventType, CGMouseButton)
    switch button {
    case "right": (down, up, mouseButton) = (.rightMouseDown, .rightMouseUp, .right)
    case "middle": (down, up, mouseButton) = (.otherMouseDown, .otherMouseUp, .center)
    default: (down, up, mouseButton) = (.leftMouseDown, .leftMouseUp, .left)
    }
    for n in 1...count {
        postMouse(down, at: target, button: mouseButton, flags: flags, clickState: Int64(n))
        usleep(10_000)
        postMouse(up, at: target, button: mouseButton, flags: flags, clickState: Int64(n))
        usleep(40_000)
    }
}

func drag(from start: CGPoint, to end: CGPoint, flags: CGEventFlags) {
    move(to: start)
    postMouse(.leftMouseDown, at: start, button: .left, flags: flags)
    let steps = 20
    for i in 1...steps {
        let t = Double(i) / Double(steps)
        let p = CGPoint(x: start.x + (end.x - start.x) * t, y: start.y + (end.y - start.y) * t)
        postMouse(.leftMouseDragged, at: p, button: .left, flags: flags)
        usleep(12_000)
    }
    postMouse(.leftMouseUp, at: end, button: .left, flags: flags)
}

func scroll(direction: String, amount: Int, at location: CGPoint?, flags: CGEventFlags) throws {
    if let location = location { move(to: location) }
    var dy: Int32 = 0, dx: Int32 = 0
    switch direction {
    case "up": dy = 1
    case "down": dy = -1
    case "left": dx = 1
    case "right": dx = -1
    default: throw HelperError(message: "unknown scroll_direction: \(direction)")
    }
    for _ in 0..<max(1, amount) {
        guard let event = CGEvent(scrollWheelEvent2Source: source, units: .line, wheelCount: 2, wheel1: dy * 3, wheel2: dx * 3, wheel3: 0) else { continue }
        event.flags = flags
        event.post(tap: .cghidEventTap)
        usleep(20_000)
    }
}

func pressKey(_ code: CGKeyCode, flags: CGEventFlags, down: Bool) {
    guard let event = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: down) else { return }
    event.flags = flags
    event.post(tap: .cghidEventTap)
}

func key(_ combo: String, repeatCount: Int) throws {
    let (flags, code) = try parseCombo(combo)
    guard let code = code else { throw HelperError(message: "no key in combo: \(combo)") }
    for _ in 0..<max(1, repeatCount) {
        pressKey(code, flags: flags, down: true)
        usleep(8_000)
        pressKey(code, flags: flags, down: false)
        usleep(25_000)
    }
}

func holdKey(_ combo: String, seconds: Double) throws {
    let (flags, code) = try parseCombo(combo)
    guard let code = code else { throw HelperError(message: "no key in combo: \(combo)") }
    pressKey(code, flags: flags, down: true)
    usleep(useconds_t(min(seconds, 300) * 1_000_000))
    pressKey(code, flags: flags, down: false)
}

func typeText(_ text: String) {
    // Post the text in small UTF-16 chunks; this is layout-independent.
    let units = Array(text.utf16)
    var index = 0
    while index < units.count {
        let chunk = Array(units[index..<min(index + 16, units.count)])
        for down in [true, false] {
            guard let event = CGEvent(keyboardEventSource: source, virtualKey: 0, keyDown: down) else { continue }
            event.keyboardSetUnicodeString(stringLength: chunk.count, unicodeString: chunk)
            event.post(tap: .cghidEventTap)
        }
        usleep(12_000)
        index += 16
    }
}

func handle(_ request: [String: Any]) throws -> Any {
    guard let op = request["op"] as? String else { throw HelperError(message: "missing op") }
    let flags = try parseFlags(request["text"] as? String)
    switch op {
    case "trusted":
        let prompt = (request["prompt"] as? Bool) ?? false
        let options = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: prompt] as CFDictionary
        return AXIsProcessTrustedWithOptions(options)
    case "display":
        let bounds = CGDisplayBounds(CGMainDisplayID())
        return ["width": bounds.width, "height": bounds.height]
    case "cursor_position":
        let p = currentLocation()
        return ["x": p.x, "y": p.y]
    case "mouse_move":
        move(to: try point(request["coordinate"]))
    case "click":
        let location = request["coordinate"] == nil ? nil : try point(request["coordinate"])
        click(button: (request["button"] as? String) ?? "left", count: (request["count"] as? Int) ?? 1, at: location, flags: flags)
    case "left_mouse_down":
        postMouse(.leftMouseDown, at: currentLocation(), button: .left)
        leftButtonDown = true
    case "left_mouse_up":
        postMouse(.leftMouseUp, at: currentLocation(), button: .left)
        leftButtonDown = false
    case "drag":
        drag(from: try point(request["start_coordinate"]), to: try point(request["coordinate"]), flags: flags)
    case "scroll":
        let location = request["coordinate"] == nil ? nil : try point(request["coordinate"])
        try scroll(direction: (request["scroll_direction"] as? String) ?? "", amount: (request["scroll_amount"] as? Int) ?? 1, at: location, flags: flags)
    case "type":
        typeText((request["value"] as? String) ?? "")
    case "key":
        try key((request["value"] as? String) ?? "", repeatCount: (request["repeat"] as? Int) ?? 1)
    case "hold_key":
        try holdKey((request["value"] as? String) ?? "", seconds: (request["duration"] as? NSNumber)?.doubleValue ?? 1)
    default:
        throw HelperError(message: "unknown op: \(op)")
    }
    return "OK"
}

setvbuf(stdout, nil, _IOLBF, 0)
while let line = readLine() {
    guard let data = line.data(using: .utf8),
          let request = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { continue }
    var response: [String: Any] = ["id": request["id"] ?? NSNull()]
    do {
        response["ok"] = true
        response["result"] = try handle(request)
    } catch let error as HelperError {
        response["ok"] = false
        response["error"] = error.message
    } catch {
        response["ok"] = false
        response["error"] = "\(error)"
    }
    if let out = try? JSONSerialization.data(withJSONObject: response), let text = String(data: out, encoding: .utf8) {
        print(text)
    }
}
