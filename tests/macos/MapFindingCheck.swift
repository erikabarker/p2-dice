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
        "observation":"Sound heard","observedOn":"2025-01-01","nextCheck":"Compare sources",
        "hypotheses":[{"title":"Trim vibration","basis":"Reported with movement"}],
        "sources":[{"title":"Inspection","path":"note.md"}]}]
      """
    let file = caseDirectory.appendingPathComponent("map-findings.json")
    try Data(json.utf8).write(to: file)
    let findings = try MapFinding.load(in: caseDirectory)
    precondition(findings.count == 1 && FindingRegion(rawValue: findings[0].region) == nil)
    precondition(findings[0].hypotheses[0].likelihood == nil)

    let inside = caseDirectory.appendingPathComponent("note.md")
    let outside = temp.appendingPathComponent("other.md")
    try Data().write(to: inside)
    try Data().write(to: outside)
    let symlink = caseDirectory.appendingPathComponent("linked.md")
    try manager.createSymbolicLink(at: symlink, withDestinationURL: outside)
    precondition(findings[0].sources[0].previewURL(in: caseDirectory) == inside.resolvingSymlinksInPath())
    for path in ["../other.md", "linked.md", outside.path, "missing.jpg", "map-findings.json"] {
      precondition(MapFinding.Source(title: "Reference", path: path).previewURL(in: caseDirectory) == nil)
    }
  }
}
