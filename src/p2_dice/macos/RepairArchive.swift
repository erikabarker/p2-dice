import Foundation
import ImageIO
import UniformTypeIdentifiers

enum RepairPriority: String, Codable, CaseIterable {
  case urgent, soon
  case canWait = "can_wait"

  var label: String {
    switch self {
    case .urgent: "Urgent"
    case .soon: "Soon"
    case .canWait: "Can wait"
    }
  }
}

struct RepairTask: Codable, Identifiable {
  let id, title: String
  let priority: RepairPriority
  let detail, source: String?
}

struct RepairRecord: Identifiable {
  var id: String { task.id }
  let task: RepairTask
  let completedAt: Date?
  let receipt: URL?
}

struct RepairArchive {
  private let directory: URL
  private let files = FileManager.default
  private var history: URL { directory.appendingPathComponent("repair-history", isDirectory: true) }
  private struct Completion: Codable {
    let task: RepairTask
    let completedAt: Date
  }

  init(settings: String) throws {
    struct Settings: Decodable { let archive: String }
    let file = URL(fileURLWithPath: settings)
    let settings = try JSONDecoder().decode(Settings.self, from: Data(contentsOf: file))
    directory =
      URL(fileURLWithPath: settings.archive, relativeTo: file.deletingLastPathComponent())
      .standardizedFileURL
  }

  private func validate(_ task: RepairTask) throws {
    guard task.id.range(of: #"\A[a-z0-9]+(?:-[a-z0-9]+)*\z"#, options: .regularExpression) != nil,
      !task.title.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    else {
      throw CocoaError(
        .fileReadCorruptFile,
        userInfo: [NSLocalizedDescriptionKey: "A repair needs a valid ID and title."])
    }
  }

  func records() throws -> [RepairRecord] {
    let seed = directory.appendingPathComponent("repairs.json")
    var pending: [String: RepairRecord] = [:]
    if files.fileExists(atPath: seed.path) {
      for task in try JSONDecoder().decode([RepairTask].self, from: Data(contentsOf: seed)) {
        try validate(task)
        guard pending[task.id] == nil else {
          throw CocoaError(
            .fileReadCorruptFile,
            userInfo: [NSLocalizedDescriptionKey: "Duplicate repair ID: " + task.id])
        }
        pending[task.id] = RepairRecord(task: task, completedAt: nil, receipt: nil)
      }
    }
    var done: [RepairRecord] = []
    if files.fileExists(atPath: history.path) {
      let decoder = JSONDecoder()
      decoder.dateDecodingStrategy = .iso8601
      for folder in try files.contentsOfDirectory(
        at: history, includingPropertiesForKeys: nil, options: [.skipsHiddenFiles])
      {
        let completion = try decoder.decode(
          Completion.self, from: Data(contentsOf: folder.appendingPathComponent("completion.json")))
        try validate(completion.task)
        guard completion.task.id == folder.lastPathComponent else {
          throw CocoaError(.fileReadCorruptFile)
        }
        let images = folder.appendingPathComponent("receipt", isDirectory: true)
        var receipt: URL?
        if files.fileExists(atPath: images.path) {
          let saved = try files.contentsOfDirectory(
            at: images, includingPropertiesForKeys: nil, options: [.skipsHiddenFiles])
          guard saved.count == 1 else { throw CocoaError(.fileReadCorruptFile) }
          receipt = saved[0]
        }
        pending.removeValue(forKey: completion.task.id)
        done.append(
          RepairRecord(task: completion.task, completedAt: completion.completedAt, receipt: receipt)
        )
      }
    }
    let open = RepairPriority.allCases.flatMap { priority in
      pending.values.filter { $0.task.priority == priority }.sorted {
        ($0.task.title, $0.id) < ($1.task.title, $1.id)
      }
    }
    return open
      + done.sorted {
        ($0.completedAt ?? .distantPast, $0.id) > ($1.completedAt ?? .distantPast, $1.id)
      }
  }

  private func publish(_ target: URL, contents: (URL) throws -> Void) throws {
    let temporary = target.deletingLastPathComponent().appendingPathComponent(
      ".\(UUID().uuidString)", isDirectory: true)
    try files.createDirectory(
      at: temporary, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
    defer { try? files.removeItem(at: temporary) }
    try contents(temporary)
    if renamex_np(temporary.path, target.path, UInt32(RENAME_EXCL)) != 0 {
      throw NSError(domain: NSPOSIXErrorDomain, code: Int(errno))
    }
  }

  private func saveImage(_ source: URL, in folder: URL) throws {
    let bytes = try Data(contentsOf: source)
    guard let image = CGImageSourceCreateWithData(bytes as CFData, nil),
      let identifier = CGImageSourceGetType(image),
      let type = UTType(identifier as String), type != .pdf,
      let ext = type.preferredFilenameExtension,
      CGImageSourceCreateThumbnailAtIndex(
        image, 0,
        [
          kCGImageSourceCreateThumbnailFromImageAlways: true,
          kCGImageSourceThumbnailMaxPixelSize: 64,
        ] as CFDictionary) != nil
    else {
      throw CocoaError(
        .fileReadCorruptFile,
        userInfo: [NSLocalizedDescriptionKey: "Choose a readable receipt photo."])
    }
    let copy = folder.appendingPathComponent("original").appendingPathExtension(ext)
    try bytes.write(to: copy, options: .withoutOverwriting)
    try files.setAttributes([.posixPermissions: 0o400], ofItemAtPath: copy.path)
  }

  func complete(_ task: RepairTask, receipt: URL? = nil, at date: Date = Date()) throws {
    try validate(task)
    try files.createDirectory(
      at: history, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
    try publish(history.appendingPathComponent(task.id)) { folder in
      if let receipt {
        let images = folder.appendingPathComponent("receipt")
        try files.createDirectory(
          at: images, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        try saveImage(receipt, in: images)
      }
      let encoder = JSONEncoder()
      encoder.dateEncodingStrategy = .iso8601
      let file = folder.appendingPathComponent("completion.json")
      try encoder.encode(Completion(task: task, completedAt: date)).write(
        to: file, options: .withoutOverwriting)
      try files.setAttributes([.posixPermissions: 0o600], ofItemAtPath: file.path)
    }
  }

  func addReceipt(_ source: URL, to task: RepairTask) throws {
    try validate(task)
    let folder = history.appendingPathComponent(task.id)
    guard files.fileExists(atPath: folder.appendingPathComponent("completion.json").path) else {
      throw CocoaError(.fileNoSuchFile)
    }
    try publish(folder.appendingPathComponent("receipt")) { try saveImage(source, in: $0) }
  }
}
