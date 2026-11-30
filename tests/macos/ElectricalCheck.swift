import Foundation

@main struct ElectricalCheck {
  static func main() throws {
    let fuses = XC70Fuse.catalog
    precondition(fuses.count == 71 && Set(fuses.map(\.id)).count == fuses.count)
    let rain = fuses.filter { $0.matches("rain sensor") }
    precondition(rain.count == 1 && rain[0].id == "11C/28" && rain[0].amps == 10)
    precondition(rain[0].matches("UEM-0080") && rain[0].drawing == 21)
    let motor = fuses.filter { $0.matches("windshield motor") }
    precondition(motor.count == 1 && motor[0].id == "11B/13" && motor[0].amps == 25)
    precondition(fuses.contains { $0.matches("cargo AWD") && $0.amps == 7.5 })
    precondition(fuses.first { $0.id == "11B/10" }?.matches("rear washer pump") == true)
    precondition(fuses.first { $0.id == "11D/12" }?.matches("rear wiper motor") == true)
    precondition(fuses.filter { $0.matches("fuse 11") }.allSatisfy { $0.number == 11 })
    precondition(fuses.filter { $0.matches("fuse 11") }.count == 3)
    precondition(fuses.filter { $0.matches("11C/2") }.map(\.id) == ["11C/2"])
    for query in ["cargo light", "vanity"] {
      precondition(fuses.filter { $0.matches(query) }.map(\.id) == ["11C/28"])
    }
    let original = ["2020-01-01 09:00 UTC · Test result · 0.1 Ω"]
    let draft = ElectricalTestDraft(target: "11C/28", note: " 0.1 Ω ", observations: original)
    precondition(!draft.confirmed(in: original))
    precondition(!draft.confirmed(in: original + ["2020-01-01 09:01 UTC · Observation · 0.1 Ω"]))
    precondition(draft.confirmed(in: original + ["2020-01-01 09:01 UTC · Test result · 0.1 Ω"]))
    let reports = try ReportArchive(settings: CommandLine.arguments[1]).shopReports()
    let history = ElectricalHistory.rows(reports)
    for report in reports {
      for module in report.modules {
        for code in module.codes {
          precondition(history.contains {
            $0.module == module.module && $0.code == code.code && $0.wording == code.description
              && $0.date == report.date && $0.source == report.source
          })
        }
      }
    }
    precondition(history.count == reports.flatMap(\.modules).flatMap(\.codes).count)
    print("\(fuses.count) fuse references; \(history.count) dated shop-code entries.")
  }
}
