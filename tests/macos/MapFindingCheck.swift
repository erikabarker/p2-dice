import Foundation

@main struct MapFindingCheck {
  static func main() throws {
    let manager = FileManager.default
    let temp = manager.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let caseDirectory = temp.appendingPathComponent("case")
    try manager.createDirectory(at: caseDirectory, withIntermediateDirectories: true)
    defer { try? manager.removeItem(at: temp) }

    let empty = try MapFinding.load(in: caseDirectory)
    precondition(empty.isEmpty)
    let json = """
      [{"id":"sample","title":"Noise","region":"unlocated","location":"Location unknown",
        "evidenceType":"shopReport","observation":"Sound heard","observedOn":"2025-01-01","nextCheck":"Compare sources",
        "hypotheses":[{"title":"Trim vibration","basis":"Reported with movement"}],
        "sources":[{"title":"Inspection","path":"note.md"}]}]
      """
    let file = caseDirectory.appendingPathComponent("map-findings.json")
    try Data(json.utf8).write(to: file)
    let findings = try MapFinding.load(in: caseDirectory)
    precondition(findings.count == 1 && FindingRegion(rawValue: findings[0].region) == nil)
    precondition(findings[0].hypotheses[0].likelihood == nil)
    precondition(findings[0].evidenceLabel == "Shop report")

    let duplicate = "[" + [String(json.dropFirst().dropLast()), String(json.dropFirst().dropLast())].joined(separator: ",") + "]"
    try Data(duplicate.utf8).write(to: file)
    do {
      _ = try MapFinding.load(in: caseDirectory)
      preconditionFailure("Expected duplicate finding identifiers to be rejected")
    } catch let error as CocoaError where error.code == .fileReadCorruptFile {
      precondition(error.localizedDescription.contains("sample"))
    }

    let inside = caseDirectory.appendingPathComponent("note.md")
    let outside = temp.appendingPathComponent("other.md")
    try Data().write(to: inside)
    try Data().write(to: outside)
    let symlink = caseDirectory.appendingPathComponent("linked.md")
    try manager.createSymbolicLink(at: symlink, withDestinationURL: outside)
    precondition(findings[0].sources[0].previewURL(in: caseDirectory) == inside.resolvingSymlinksInPath())
    let receipt = caseDirectory.appendingPathComponent("sensor.json")
    try Data("{}".utf8).write(to: receipt)
    try Data().write(to: caseDirectory.appendingPathComponent("script.sh"))
    precondition(MapFinding.Source(title: "Report", path: "sensor.json").previewURL(in: caseDirectory) != nil)
    for path in ["../other.md", "linked.md", outside.path, "missing.jpg", "script.sh"] {
      precondition(MapFinding.Source(title: "Reference", path: path).previewURL(in: caseDirectory) == nil)
    }
  }
}
