import CoreGraphics
import Foundation

enum FindingRegion: String, Decodable {
  case engineBay, windshield, dashboard, leftFrontDoor, rightFrontDoor, cabin, rearDriveline, cargo, front, rear

  var bounds: CGRect {
    switch self {
    case .engineBay: CGRect(x: 0.04, y: 0.13, width: 0.18, height: 0.74)
    case .windshield: CGRect(x: 0.22, y: 0.17, width: 0.11, height: 0.66)
    case .dashboard: CGRect(x: 0.25, y: 0.17, width: 0.10, height: 0.66)
    case .leftFrontDoor: CGRect(x: 0.37, y: 0.72, width: 0.17, height: 0.17)
    case .rightFrontDoor: CGRect(x: 0.37, y: 0.11, width: 0.17, height: 0.17)
    case .cabin: CGRect(x: 0.33, y: 0.18, width: 0.39, height: 0.64)
    case .rearDriveline: CGRect(x: 0.70, y: 0.34, width: 0.16, height: 0.32)
    case .cargo: CGRect(x: 0.77, y: 0.16, width: 0.16, height: 0.68)
    case .front: CGRect(x: 0.02, y: 0.13, width: 0.12, height: 0.74)
    case .rear: CGRect(x: 0.88, y: 0.13, width: 0.10, height: 0.74)
    }
  }
}

struct MapFinding: Decodable, Equatable, Identifiable {
  let id, title, location, observation, observedOn, nextCheck: String
  let region: String
  let hypotheses: [Hypothesis]
  let sources: [Source]
  let component, electricalSearch, evidenceType: String?

  var evidenceLabel: String {
    switch evidenceType {
    case "shopReport": "Shop report"
    case "ownerReport": "Owner report"
    default: "Observation"
    }
  }

  struct Hypothesis: Decodable, Equatable {
    let title, basis: String
    let likelihood: String?
  }

  struct Source: Decodable, Equatable {
    let title, path: String

    func previewURL(in directory: URL) -> URL? {
      let base = directory.standardizedFileURL.resolvingSymlinksInPath()
      let file = base.appendingPathComponent(path).standardizedFileURL.resolvingSymlinksInPath()
      let types = ["jpg", "jpeg", "png", "heic", "pdf", "md", "txt", "csv", "json"]
      guard !path.hasPrefix("/"), file.pathComponents.starts(with: base.pathComponents),
        types.contains(file.pathExtension.lowercased()),
        (try? file.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true
      else { return nil }
      return file
    }
  }

  static func load(in directory: URL) throws -> [MapFinding] {
    let file = directory.appendingPathComponent("map-findings.json")
    let root = directory.standardizedFileURL.resolvingSymlinksInPath()
    guard file.standardizedFileURL.resolvingSymlinksInPath().pathComponents.starts(with: root.pathComponents)
    else { throw CocoaError(.fileReadNoPermission) }
    do {
      let findings = try JSONDecoder().decode([MapFinding].self, from: Data(contentsOf: file))
      var ids = Set<String>()
      if let duplicate = findings.first(where: { !ids.insert($0.id).inserted }) {
        throw CocoaError(.fileReadCorruptFile, userInfo: [
          NSLocalizedDescriptionKey: "Two findings use the same identifier “" + duplicate.id + "”."
        ])
      }
      return findings
    } catch let error as CocoaError where error.code == .fileReadNoSuchFile { return [] }
  }
}
