// applimits — Antigravity와 Muse의 사용량 화면을 뒤에서 열어 한도 글자만 읽고 다시 닫는다.
//
// 인자를 받지 않는다. 할 수 있는 일은 아래 두 순서뿐이다 (손쉬운 사용 권한을 다른 용도로 쓰지 못하게).
//   Antigravity: Settings → Models & Usage → Refresh quota and credits data → 읽기 → Close
//   Muse:        메뉴 막대 Muse > 설정 → 읽기 → 닫기
// 사용자가 그 앱을 쓰는 중이면 건너뛴다. 대화 내용은 저장하지 않고 한도 구역의 글자만 남긴다.
// 다시 빌드하면 손쉬운 사용 권한을 다시 켜야 한다.
import AppKit
import ApplicationServices
import Foundation

let stateDir = NSHomeDirectory() + "/.ai-usage-dashboard"

func attr(_ e: AXUIElement, _ n: String) -> CFTypeRef? {
    var v: CFTypeRef?
    return AXUIElementCopyAttributeValue(e, n as CFString, &v) == .success ? v : nil
}
func str(_ e: AXUIElement, _ n: String) -> String { (attr(e, n) as? String) ?? "" }
func kids(_ e: AXUIElement) -> [AXUIElement] { (attr(e, kAXChildrenAttribute) as? [AXUIElement]) ?? [] }

func walk(_ roots: [AXUIElement], limit: Int = 8000, _ visit: (AXUIElement, String) -> Bool) {
    var stack = Array(roots.reversed()), n = 0
    while let e = stack.popLast(), n < limit {
        n += 1
        if !visit(e, str(e, kAXRoleAttribute)) { return }
        stack.append(contentsOf: kids(e).reversed())
    }
}
func windows(_ app: AXUIElement) -> [AXUIElement] { (attr(app, kAXWindowsAttribute) as? [AXUIElement]) ?? [] }

func button(_ app: AXUIElement, _ title: String) -> AXUIElement? {
    var hit: AXUIElement?
    walk(windows(app)) { e, role in
        if role == "AXButton", [str(e, kAXTitleAttribute), str(e, kAXDescriptionAttribute)].contains(title) { hit = e; return false }
        return true
    }
    if hit == nil && (title == "Settings" || title == "Models & Usage") {  // 이름이 안쪽 글자에만 있는 버튼
        walk(windows(app)) { e, role in
            if role == "AXButton" {
                var t = ""
                walk([e], limit: 12) { c, r in if r == "AXStaticText" { t += str(c, kAXValueAttribute) }; return true }
                if t == title { hit = e; return false }
            }
            return true
        }
    }
    return hit
}
func press(_ e: AXUIElement) -> Bool { AXUIElementPerformAction(e, kAXPressAction as CFString) == .success }

func texts(_ app: AXUIElement) -> [String] {
    var out: [String] = []
    walk(windows(app)) { e, role in
        if role == "AXStaticText" { let v = str(e, kAXValueAttribute); if !v.isEmpty { out.append(v) } }
        return true
    }
    return out
}
func poll<T>(_ seconds: Double, _ f: () -> T?) -> T? {
    let end = Date().addingTimeInterval(seconds)
    repeat { if let v = f() { return v }; usleep(400_000) } while Date() < end
    return nil
}

struct Fail: Error { let msg: String }

func target(_ bundle: String) throws -> AXUIElement {
    guard let a = NSRunningApplication.runningApplications(withBundleIdentifier: bundle).first else { throw Fail(msg: "앱이 꺼져 있음") }
    let idle = CGEventSource.secondsSinceLastEventType(.combinedSessionState, eventType: CGEventType(rawValue: ~0)!)
    if NSWorkspace.shared.frontmostApplication?.bundleIdentifier == bundle && idle < 60 { throw Fail(msg: "사용 중이라 건너뜀") }
    let app = AXUIElementCreateApplication(a.processIdentifier)
    AXUIElementSetMessagingTimeout(app, 3)
    return app
}

func antigravity() throws -> [String] {
    let app = try target("com.google.antigravity")
    AXUIElementSetAttributeValue(app, "AXManualAccessibility" as CFString, kCFBooleanTrue)  // Electron 글자 정보 켜기
    var opened = false
    var tab = button(app, "Models & Usage")
    if tab == nil {
        guard let s = poll(5, { button(app, "Settings") }), press(s) else { throw Fail(msg: "Settings 버튼을 찾지 못함") }
        opened = true
        tab = poll(5) { button(app, "Models & Usage") }
    }
    defer { if opened, let c = button(app, "Close") { _ = press(c) } }
    guard let t = tab, press(t), let r = poll(5, { button(app, "Refresh quota and credits data") }), press(r)
    else { throw Fail(msg: "Models & Usage 화면을 열지 못함") }
    usleep(1_200_000)
    let ok = poll(30) { () -> [String]? in
        let all = texts(app)
        guard let i = all.firstIndex(of: "Gemini Models") else { return nil }
        let part = Array(all[i...].prefix(16))
        return part.contains { $0.hasSuffix("%") } ? part : nil
    }
    guard let part = ok else { throw Fail(msg: "한도 값이 나타나지 않음") }
    let plan = texts(app).filter { $0.hasPrefix("Your plan") }.prefix(1)
    return Array(plan) + part
}

func muse() throws -> [String] {
    let app = try target("com.meta.endo")
    let find = { () -> [String]? in
        let all = texts(app)
        guard let i = all.firstIndex(where: { $0.hasSuffix(" 요금제") && $0.count < 20 }) else { return nil }
        let part = Array(all[i...].prefix(8))
        return part.contains { $0.contains("% 사용") } ? part : nil
    }
    if let already = find() { return already }
    guard let bar = attr(app, kAXMenuBarAttribute) else { throw Fail(msg: "메뉴 막대를 읽지 못함") }
    var item: AXUIElement?
    for top in kids(bar as! AXUIElement) where str(top, kAXTitleAttribute) == "Muse" {
        walk([top], limit: 60) { e, role in
            if role == "AXMenuItem", str(e, kAXTitleAttribute) == "설정" { item = e; return false }
            return true
        }
    }
    guard let m = item, press(m) else { throw Fail(msg: "설정 메뉴를 찾지 못함") }
    let got = poll(12, find)
    if let c = button(app, "닫기") { _ = press(c) }
    guard let part = got else { throw Fail(msg: "사용량 글자를 찾지 못함") }
    return part
}

// 설치할 때 고른 서비스만 연다
let config = (try? JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: stateDir + "/config.json")))) as? [String: Any]
let services = config?["services"] as? [String] ?? []

var out: [String: Any] = [:]
if AXIsProcessTrusted() {
    for (id, f) in [("gemini", antigravity), ("muse", muse)] as [(String, () throws -> [String])] where services.contains(id) {
        do { out[id] = ["texts": try f()] } catch let e as Fail { out[id] = ["error": e.msg] } catch { out[id] = ["error": "\(error)"] }
    }
} else {
    // 처음 한 번만 시스템 안내창을 띄워 목록에 올린다. 켜는 것은 사람이 한다.
    let mark = stateDir + "/.ax_prompted"
    if !FileManager.default.fileExists(atPath: mark) {
        _ = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
        FileManager.default.createFile(atPath: mark, contents: nil)
    }
    out["gemini"] = ["error": "손쉬운 사용 권한 없음"]
    out["muse"] = ["error": "손쉬운 사용 권한 없음"]
}
out["at"] = Date().timeIntervalSince1970
let data = try JSONSerialization.data(withJSONObject: out, options: [.sortedKeys, .withoutEscapingSlashes])
try data.write(to: URL(fileURLWithPath: stateDir + "/app_limits.json"), options: .atomic)
