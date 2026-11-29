import CryptoKit
import Foundation
import PDFKit

struct ReportArchive {
  let directory: URL

  init(settings: String) throws {
    struct Paths: Decodable { let archive: String }
    let file = URL(fileURLWithPath: settings)
    let paths = try JSONDecoder().decode(Paths.self, from: Data(contentsOf: file))
    directory = URL(fileURLWithPath: paths.archive, relativeTo: file.deletingLastPathComponent())
      .standardizedFileURL.appendingPathComponent("scan-reports", isDirectory: true)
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
