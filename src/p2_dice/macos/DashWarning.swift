import ImageIO
import Vision

enum DashWarning: String, Identifiable {
  case lowBeam = "low-beam"
  case position, stop, unspecified
  var id: String { rawValue }
  var text: String {
    switch self {
    case .lowBeam: return "BULB FAILURE LOW BEAM"
    case .position: return "BULB FAILURE POSITION LIGHT"
    case .stop: return "BULB FAILURE STOP LAMP"
    case .unspecified: return "BULB FAILURE"
    }
  }

  static func read(_ url: URL) throws -> DashWarning? {
    guard url.isFileURL, let source = CGImageSourceCreateWithURL(url as CFURL, nil),
      let image = CGImageSourceCreateThumbnailAtIndex(
        source, 0,
        [
          kCGImageSourceCreateThumbnailFromImageAlways: true,
          kCGImageSourceCreateThumbnailWithTransform: true,
          kCGImageSourceThumbnailMaxPixelSize: 3200,
        ] as CFDictionary)
    else { throw CocoaError(.fileReadCorruptFile) }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["en-US"]
    request.usesLanguageCorrection = false
    try VNImageRequestHandler(cgImage: image).perform([request])
    let lines = (request.results ?? []).map { observation -> (String, CGRect) in
      let best = observation.topCandidates(1).first
      let text = (best?.confidence ?? 0) >= 0.85 ? (best?.string ?? "") : ""
      return (
        text.uppercased().split(whereSeparator: { $0.isWhitespace }).joined(separator: " "),
        observation.boundingBox
      )
    }
    var matches = Set<DashWarning>()
    for start in lines.indices {
      var phrase = ""
      var match: DashWarning?
      for i in start..<min(start + 4, lines.count) {
        let (text, box) = lines[i]
        guard !text.isEmpty else { break }
        if i > start {
          let prev = lines[i - 1].1
          guard box.midY < prev.midY, prev.minY - box.maxY < 1.5 * max(prev.height, box.height),
            box.minX < prev.maxX, box.maxX > prev.minX
          else { break }
        }
        phrase += (phrase.isEmpty ? "" : " ") + text
        if let exact = [lowBeam, position, stop].first(where: { $0.text == phrase }) {
          match = exact
          break
        }
        if phrase == unspecified.text || phrase.hasPrefix(unspecified.text + " ") {
          match = .unspecified
        }
      }
      if let match { matches.insert(match) }
    }
    return matches.count > 1 ? .unspecified : matches.first
  }
}
