import Foundation

struct XC70Fuse: Identifiable {
  enum Panel: String, CaseIterable {
    case engine = "Engine bay"
    case dash = "Left end of dashboard"
    case rear = "Left cargo trim"

    var prefix: String {
      switch self {
      case .engine: "11B"
      case .dash: "11C"
      case .rear: "11D"
      }
    }
    var manualPage: Int {
      switch self {
      case .engine: 119
      case .dash: 120
      case .rear: 121
      }
    }
  }

  let panel: Panel
  let number: Int
  let amps: Double
  let circuit: String
  var id: String { "\(panel.prefix)/\(number)" }
  var rainFeed: Bool { id == "11C/28" }
  var drawing: Int {
    switch panel {
    case .engine: number <= 10 ? 15 : 16
    case .dash:
      switch number {
      case ...7: 17
      case ...13: 18
      case ...20: 19
      case ...23: 20
      case ...28: 21
      case ...34: 22
      default: 23
      }
    case .rear: number <= 10 ? 24 : 25
    }
  }

  // Occupied ordinary positions listed in Volvo's US MY2004 XC70 owner's manual, pp. 119–121.
  static let catalog: [Self] = Panel.allCases.flatMap { panel in
    let rows: [(Int, Double, String)] =
      switch panel {
      case .engine:
        [
          (1, 25, "Accessory supply"), (2, 20, "Auxiliary lights (option)"),
          (4, 20, "Oxygen sensors"), (5, 10, "Crankcase heater and solenoids"),
          (6, 15, "Airflow sensor, engine controller and injectors"),
          (7, 10, "Electronic throttle"),
          (8, 10, "A/C compressor, accelerator sensor and electronics-box fan"),
          (9, 15, "Horn"), (10, 10, "Rear window washer pump and relay"),
          (11, 20, "Ignition coils"),
          (12, 5, "Brake-light switch"), (13, 25, "Windshield wiper motor"),
          (14, 30, "ABS and traction control"),
          (16, 15, "Windshield and optional headlamp washers"),
          (17, 10, "Right low beam"), (18, 10, "Left low beam"),
          (19, 30, "ABS and traction control"),
          (20, 15, "Left high beam"), (21, 15, "Right high beam"), (22, 25, "Starter"),
          (23, 5, "Engine controller"),
        ]
      case .dash:
        [
          (1, 15, "Low beams"), (2, 20, "High beams"), (3, 30, "Driver's power seat"),
          (4, 30, "Passenger power seat"), (5, 15, "Variable-assist steering and vacuum pump"),
          (7, 15, "Left front seat heater"), (8, 15, "Right front seat heater"),
          (9, 5, "ABS and traction control"), (10, 10, "Daytime running lights"),
          (11, 10, "Daytime running lights"), (12, 15, "Headlamp wipers (option)"),
          (13, 15, "Cabin 12 V outlet"), (14, 5, "Passenger power seat"),
          (15, 5, "Audio and navigation"), (16, 20, "Audio"), (17, 30, "Audio amplifier"),
          (18, 15, "Front fog lamps"), (19, 10, "Navigation display"),
          (21, 10, "Automatic transmission, shift lock and D2 relay feed"),
          (22, 20, "Turn signals"),
          (23, 5, "Light switch, climate controls, diagnostic socket and column stalks"),
          (24, 10, "D1 relay, climate, driver's seat and instrument display"),
          (25, 10, "Ignition switch, starter relay, engine controller and SRS"),
          (26, 30, "Cabin blower"),
          (28, 10, "Upper electronic module, rain sensor, cargo and vanity lights"),
          (30, 7.5, "Left parking lights"),
          (31, 7.5, "Right parking lights and license plate lights"),
          (32, 10, "Central electronics, glovebox and courtesy lights"),
          (33, 15, "Fuel pump"),
          (34, 15, "Moonroof"), (35, 25, "Left mirror, power windows and locking"),
          (36, 25, "Right mirror, power windows and locking"), (37, 30, "Rear power windows"),
          (38, 5, "Alarm siren"),
        ]
      case .rear:
        [
          (1, 10, "Rear electronic module"), (2, 10, "Rear fog lamp"),
          (3, 15, "Brake-lamp feed to 11D/14 and trailer connector"), (4, 10, "Reverse lamps"),
          (5, 5, "Rear defogger relay and accessories"),
          (6, 10, "Tailgate unlocking"), (7, 15, "Cargo 12 V outlet (option)"),
          (8, 20, "Rear door locking and fuel filler door"), (9, 15, "Trailer battery feed"),
          (10, 10, "CD changer and navigation"), (11, 15, "Accessory electronics module"),
          (12, 15, "Tailgate rear window wiper motor"), (13, 15, "Cargo subwoofer (option)"),
          (14, 7.5, "Left and right brake lamps"), (15, 20, "Trailer ignition feed"),
          (17, 7.5, "AWD controller"),
        ]
      }
    return rows.map { Self(panel: panel, number: $0.0, amps: $0.1, circuit: $0.2) }
  }

  func matches(_ text: String) -> Bool {
    let words = text.lowercased().split(whereSeparator: \.isWhitespace)
    if words.count == 1, let first = words.first, let slot = Int(first) { return number == slot }
    if let fuseWord = words.firstIndex(of: "fuse"), fuseWord + 1 < words.count,
      let slot = Int(words[fuseWord + 1].trimmingCharacters(in: CharacterSet(charactersIn: "#"))),
      slot != number
    {
      return false
    }
    for word in words where word.hasPrefix("11") && word.contains("/") {
      if word != Substring(id.lowercased()) { return false }
    }
    let terms = [
      id, "fuse \(number) #\(number)", circuit, panel.rawValue,
      rainFeed ? "UEM-0080 7/149 54/16" : "",
    ]
    return electricalMatches(text, in: terms)
  }
}

struct ElectricalHistory: Identifiable {
  let id, date, source, module, code, wording: String

  static func rows(_ reports: [ReportArchive.ShopReport]) -> [Self] {
    var rows: [Self] = []
    for (r, report) in reports.enumerated() {
      for (m, module) in report.modules.enumerated() {
        for (c, code) in module.codes.enumerated() {
          rows.append(
            Self(
              id: "report-\(r)-\(m)-\(c)", date: report.date, source: report.source,
              module: module.module, code: code.code, wording: code.description))
        }
      }
    }
    return rows.sorted { $0.date > $1.date }
  }
}

func electricalMatches(_ query: String, in fields: [String]) -> Bool {
  let text = fields.joined(separator: " ")
  return query.split(whereSeparator: \.isWhitespace).allSatisfy {
    text.localizedCaseInsensitiveContains(String($0))
  }
}

struct ElectricalTestDraft {
  let target, note: String
  private let previousMatches: Int

  init(target: String, note: String, observations: [String]) {
    self.target = target
    self.note = note.trimmingCharacters(in: .whitespacesAndNewlines)
    let suffix = " · Test result · " + self.note
    previousMatches = observations.filter { $0.hasSuffix(suffix) }.count
  }

  func confirmed(in observations: [String]) -> Bool {
    observations.filter { $0.hasSuffix(" · Test result · " + note) }.count > previousMatches
  }
}
