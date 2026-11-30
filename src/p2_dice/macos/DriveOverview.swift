import Foundation

extension CaseData.Trip {
  var recordingDate: Date? {
    guard name.hasPrefix("trip-"), let stamp = name.dropFirst(5).split(separator: "-").first,
      stamp.hasSuffix("Z"), stamp.count >= 16 else { return nil }
    let formatter = DateFormatter()
    formatter.locale = Locale(identifier: "en_US_POSIX")
    formatter.timeZone = .gmt
    formatter.dateFormat = "yyyyMMdd'T'HHmmss"
    formatter.isLenient = false
    return formatter.date(from: String(stamp.prefix(15)))
  }

  var title: String {
    recordingDate?.formatted(date: .abbreviated, time: .shortened) ?? "Saved drive"
  }

  func reportURL(settings: URL) -> URL? {
    struct Settings: Decodable { let drive_reports: [String: String]? }
    guard let bytes = try? Data(contentsOf: settings),
      let values = try? JSONDecoder().decode(Settings.self, from: bytes),
      let path = values.drive_reports?[name], !path.hasPrefix("/") else { return nil }
    let directory = settings.deletingLastPathComponent().resolvingSymlinksInPath()
    let report = directory.appendingPathComponent(path).standardizedFileURL.resolvingSymlinksInPath()
    guard report.path.hasPrefix(directory.path + "/"), report.pathExtension.lowercased() == "pdf",
      FileManager.default.isReadableFile(atPath: report.path) else { return nil }
    return report
  }
}

extension CaseData {
  var lastDrive: Trip? {
    trips.compactMap { trip in trip.recordingDate.map { ($0, trip) } }
      .max { $0.0 < $1.0 }?.1 ?? trips.last
  }

  var recordingSource: String? {
    for evidence in sensor_evidence ?? [] {
      let measured = evidence.readings.filter { $0.status == "replied" && $0.value != nil }
      let sources = Dictionary(grouping: measured, by: \.source).filter { _, readings in
        Set(readings.map(\.pid)).isSuperset(of: ["0D", "0C", "10"])
      }
      if sources.count == 1 { return sources.keys.first }
    }
    for entry in discoveries.reversed() {
      let candidates = entry.data.sources.filter { source in
        ["speed_kph", "rpm", "maf_gps"].allSatisfy { source.signals[$0] == "advertised" }
      }
      if candidates.count == 1 { return candidates.first?.source_address }
      if candidates.count > 1 { return nil }
    }
    return nil
  }
}
