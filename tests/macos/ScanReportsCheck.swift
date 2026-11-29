import AppKit
import PDFKit

@main
enum ScanReportsCheck {
  static func main() throws {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: root) }
    let settings = root.appendingPathComponent("case.json")
    try Data(#"{"archive":"archive"}"#.utf8).write(to: settings)
    let archive = try ReportArchive(settings: settings.path)
    let source = root.appendingPathComponent("synthetic-original.pdf")
    let bytes = NSMutableData()
    var box = CGRect(x: 0, y: 0, width: 200, height: 100)
    let context = CGContext(consumer: CGDataConsumer(data: bytes)!, mediaBox: &box, nil)!
    context.beginPDFPage(nil)
    context.fill(box)
    context.endPDFPage()
    context.closePDF()
    try (bytes as Data).write(to: source)
    let saved = try archive.save(source)
    let duplicate = try archive.save(source)
    let listed = try archive.reports()
    let archivedBytes = try Data(contentsOf: saved)
    let mode =
      try FileManager.default.attributesOfItem(atPath: saved.path)[.posixPermissions] as? Int
    precondition(
      saved == duplicate
        && listed.map { $0.resolvingSymlinksInPath().path } == [
          saved.resolvingSymlinksInPath().path
        ] && archivedBytes == bytes as Data)
    precondition(mode == 0o400 && PDFDocument(url: saved)?.pageCount == 1)
    try Data("invalid".utf8).write(to: source)
    do {
      _ = try archive.save(source)
      fatalError("Invalid PDF accepted")
    } catch is CocoaError {}
    print(
      "Verified original PDF bytes, deduplication, read-only archive, reopening and invalid input.")
  }
}
