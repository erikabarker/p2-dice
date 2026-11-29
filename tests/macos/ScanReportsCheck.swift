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
    let absent = try archive.shopReports()
    precondition(absent.isEmpty)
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
    let history = root.appendingPathComponent("archive/shop-scan.json")
    try Data(
      """
      {"reports":[{"date":"2000-01-01","source":"Example service report","modules":[
      {"module":"CEM","codes":[{"code":"CEM-1234","description":"Recorded fault"}]},
      {"module":"TCM","codes":[]}]}]}
      """.utf8
    ).write(to: history)
    let reports = try archive.shopReports()
    precondition(reports.count == 1)
    let report = reports[0]
    precondition(report.date == "2000-01-01" && report.source == "Example service report")
    let fault = report.result(for: "CEM")?.codes.first
    precondition(fault?.code == "CEM-1234" && fault?.description == "Recorded fault")
    precondition(report.result(for: "TCM")?.codes.isEmpty == true)
    precondition(report.result(for: "ABS") == nil && report.unlisted(in: ["ABS", "TCM", "CEM"]) == ["ABS"])
    try Data(
      #"{"reports":[{"date":"2000-01-01","source":"Incomplete","modules":[{"module":"ABS"}]}]}"#
        .utf8
    )
    .write(to: history)
    do {
      _ = try archive.shopReports()
      fatalError("Missing code list treated as a clean read")
    } catch is DecodingError {}
    try Data("invalid".utf8).write(to: source)
    do {
      _ = try archive.save(source)
      fatalError("Invalid PDF accepted")
    } catch is CocoaError {}
    print(
      "Verified original PDF bytes, deduplication, read-only archive, reopening and invalid input.")
  }
}
