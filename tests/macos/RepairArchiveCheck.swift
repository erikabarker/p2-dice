import AppKit

@main enum RepairArchiveCheck {
  static func main() throws {
    let files = FileManager.default
    let root = files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let directory = root.appendingPathComponent("archive")
    try files.createDirectory(at: directory, withIntermediateDirectories: true)
    defer { try? files.removeItem(at: root) }
    let settings = root.appendingPathComponent("case.json")
    try Data(#"{"archive":"archive"}"#.utf8).write(to: settings)
    func reopen() throws -> RepairArchive { try RepairArchive(settings: settings.path) }
    func seed(_ tasks: [RepairTask]) throws {
      try JSONEncoder().encode(tasks).write(to: directory.appendingPathComponent("repairs.json"))
    }
    func rejects(_ operation: () throws -> Void) {
      do {
        try operation()
        fatalError("Expected rejection")
      } catch {}
    }
    func task(_ id: String, _ title: String, _ priority: RepairPriority) -> RepairTask {
      RepairTask(id: id, title: title, priority: priority, detail: "Synthetic test", source: nil)
    }
    let first = task("first-item", "First task", .urgent)
    let second = task("second-item", "Second task", .soon)
    let third = task("third-item", "Third task", .canWait)
    let archive = try reopen()
    try seed([third, second, first])
    let initial = try archive.records()
    precondition(initial.map(\.id) == [first.id, second.id, third.id])

    let at = Date(timeIntervalSince1970: 1_760_000_000)
    let source = root.appendingPathComponent("receipt.photo")
    try Data("Not a photo".utf8).write(to: source)
    rejects { try archive.complete(first, receipt: source, at: at) }
    let pending = try reopen().records()
    precondition(pending.allSatisfy { $0.completedAt == nil })
    try archive.complete(first, at: at)
    rejects { try archive.complete(first) }

    let image = NSBitmapImageRep(
      bitmapDataPlanes: nil, pixelsWide: 2, pixelsHigh: 2, bitsPerSample: 8, samplesPerPixel: 4,
      hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    let original = image.representation(using: .png, properties: [:])!
    try original.write(to: source)
    try archive.addReceipt(source, to: first)
    try archive.complete(second, receipt: source, at: at.addingTimeInterval(60))
    rejects { try archive.addReceipt(source, to: first) }
    try files.removeItem(at: source)
    try seed([task(third.id, "Revised work", .urgent)])
    let reloaded = try reopen().records()
    precondition(reloaded.map(\.id) == [third.id, second.id, first.id])
    precondition(reloaded[0].task.priority == .urgent && reloaded[0].task.title == "Revised work")
    precondition(reloaded[2].task.title == first.title && reloaded[2].completedAt == at)
    for record in reloaded.suffix(2) {
      let copy = record.receipt!
      let bytes = try Data(contentsOf: copy)
      let permissions = try files.attributesOfItem(atPath: copy.path)[.posixPermissions] as? Int
      precondition(copy.pathExtension == "png" && bytes == original && permissions == 0o400)
    }
    let invalid = task("../elsewhere", "Invalid", .soon)
    rejects { try archive.complete(invalid) }
    try seed([invalid])
    rejects { _ = try archive.records() }
    try seed([third, third])
    rejects { _ = try archive.records() }
    print(
      "Verified repair priority, completion time, partial-failure rollback, receipt integrity, late attachment and retained history."
    )
  }
}
