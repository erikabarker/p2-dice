import CryptoKit
import Foundation
import PDFKit

struct ReportArchive {
  private let archive: URL
  private var directory: URL { archive.appendingPathComponent("scan-reports", isDirectory: true) }

  init(settings: String) throws {
    struct Paths: Decodable { let archive: String }
    let file = URL(fileURLWithPath: settings)
    let paths = try JSONDecoder().decode(Paths.self, from: Data(contentsOf: file))
    archive =
      URL(fileURLWithPath: paths.archive, relativeTo: file.deletingLastPathComponent())
      .standardizedFileURL
  }

  struct ShopReport: Decodable {
    struct ModuleResult: Decodable {
      struct Code: Decodable { let code, description: String }
      let module: String
      let codes: [Code]
    }
    let date, source: String
    let modules: [ModuleResult]

    func result(for module: String) -> ModuleResult? {
      modules.first { $0.module == module }
    }

    func unlisted(in catalog: [String]) -> [String] {
      let listed = Set(modules.map(\.module))
      return catalog.filter { !listed.contains($0) }.sorted()
    }
  }

  func shopReports() throws -> [ShopReport] {
    struct Index: Decodable { let reports: [ShopReport] }
    let file = archive.appendingPathComponent("shop-scan.json")
    do {
      return try JSONDecoder().decode(Index.self, from: Data(contentsOf: file)).reports
    } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
      return []
    }
  }

  func electricalTestCount(component: String, note: String) throws -> Int {
    struct Finding: Decodable { let component, kind, note: String }
    let records = try FileManager.default.contentsOfDirectory(at: archive, includingPropertiesForKeys: nil)
    var matches = 0
    for file in records where file.lastPathComponent.hasPrefix("component-") && file.pathExtension == "json" {
      let finding = try JSONDecoder().decode(Finding.self, from: Data(contentsOf: file))
      if finding.component == component && finding.kind == "tested" && finding.note == note { matches += 1 }
    }
    return matches
  }

  func reports() throws -> [URL] {
    guard FileManager.default.fileExists(atPath: directory.path) else { return [] }
    return try FileManager.default.contentsOfDirectory(
      at: directory, includingPropertiesForKeys: [.creationDateKey], options: [.skipsHiddenFiles]
    ).filter {
      $0.lastPathComponent.range(of: "^report-[0-9a-f]{64}\\.pdf$", options: .regularExpression)
        != nil
    }
    .sorted { $0.importDate > $1.importDate }
  }

  func save(_ source: URL) throws -> URL {
    let bytes = try Data(contentsOf: source)
    guard let pdf = PDFDocument(data: bytes), !pdf.isLocked, pdf.pageCount > 0 else {
      throw CocoaError(
        .fileReadCorruptFile,
        userInfo: [
          NSLocalizedDescriptionKey: "Choose a readable, unlocked PDF with at least one page."
        ])
    }
    let digest = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
    let target = directory.appendingPathComponent("report-\(digest).pdf")
    let files = FileManager.default
    try files.createDirectory(
      at: directory, withIntermediateDirectories: true,
      attributes: [.posixPermissions: 0o700])
    let temporary = directory.appendingPathComponent(".\(UUID().uuidString)")
    try bytes.write(to: temporary, options: .withoutOverwriting)
    defer { try? files.removeItem(at: temporary) }
    try files.setAttributes([.posixPermissions: 0o400], ofItemAtPath: temporary.path)
    if renamex_np(temporary.path, target.path, UInt32(RENAME_EXCL)) != 0 {
      let code = errno
      guard code == EEXIST else { throw NSError(domain: NSPOSIXErrorDomain, code: Int(code)) }
      guard try Data(contentsOf: target) == bytes else { throw CocoaError(.fileReadCorruptFile) }
    }
    return target
  }
}

extension URL {
  var importDate: Date {
    (try? resourceValues(forKeys: [.creationDateKey]).creationDate) ?? .distantPast
  }
}
