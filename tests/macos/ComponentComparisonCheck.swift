import Foundation

@main
struct ComponentComparisonCheck {
  static func main() {
    let early = "2026-11-29T21:48:30.010040+00:00"
    let late = "2026-11-29T21:49:20.010040+00:00"
    let rest = ComponentComparison.Capture(time: early, readings: [
      sample("49", "0x12", early, 12), sample("4A", "0x12", early, 15),
      sample("49", "0x13", early, 4), sample("49", "0x14", early, 11),
      sample("49", "0x15", early, 30), sample("4A", "0x16", late, 2),
      sample("11", "0x12", early, 4),
    ])
    let pressed = ComponentComparison.Capture(time: late, readings: [
      sample("49", "0x12", late, 40), sample("4A", "0x12", late, 15),
      sample("49", "0x14", late, 30, unit: "V"),
      sample("49", "0x15", late, 25), sample("4A", "0x16", early, 30),
      sample("11", "0x12", late, 9),
    ])
    let results = ComponentComparison.compare(rest, pressed, check: .pedal)
    precondition(results.map(\.verdict) == [
      "Increase observed", "No change observed", "Missing comparable readings",
      "Missing comparable readings", "Decrease observed", "Missing comparable readings",
    ])
    let rise = results[0]
    precondition(rise.source == "0x12" && rise.pid == "49")
    precondition(rise.before?.time == early && rise.after?.time == late)
    precondition(rise.before?.value == 12 && rise.after?.value == 40)
    precondition(ComponentComparison.timestamp("2026-11-29T21:49:20+00:00") != nil)
    let throttleBefore = ComponentComparison.Capture(time: early, readings: [
      sample("4C", "0x12", early, 3), sample("11", "0x12", early, 8),
      sample("4C", "0x13", early, 3),
    ])
    let throttleAfter = ComponentComparison.Capture(time: late, readings: [
      sample("4C", "0x12", late, 30), sample("11", "0x12", late, 31),
      sample("11", "0x14", late, 21),
    ])
    let throttle = ComponentComparison.compare(throttleBefore, throttleAfter, check: .throttle)
    precondition(throttle.map(\.change) == [27, 23, nil, nil, nil, nil])
    precondition(throttle.map(\.source) == ["0x12", "0x12", "0x13", "0x13", "0x14", "0x14"])
    let temperatures = ComponentComparison.temperatures(.init(time: early, readings: [
      sample("05", "0x12", early, 15, unit: "°C"), sample("0F", "0x12", late, 18, unit: "°C"),
      sample("05", "0x13", early, 22, unit: "°C"), sample("0F", "0x14", late, 8, unit: "°C"),
      sample("05", "0x15", early, 15, unit: "°C"), sample("0F", "0x15", late, 58, unit: "°F"),
    ]))
    precondition(temperatures.map(\.difference) == [-3, nil, nil, nil])
    precondition(temperatures[0].coolant?.time == early && temperatures[0].intake?.time == late)
  }

  static func sample(
    _ pid: String, _ source: String, _ time: String, _ value: Double, unit: String = "%"
  ) -> SensorEvidence.Reading {
    SensorEvidence.Reading(source: source, pid: pid, label: "Synthetic channel", unit: unit,
      status: "replied", raw: nil, time: time, value: value)
  }
}
