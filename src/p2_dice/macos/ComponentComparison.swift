import Foundation

struct ComponentComparison {
  enum Check: String, CaseIterable, Identifiable {
    case pedal = "Accelerator pedal response"
    case throttle = "Throttle actuator feedback"
    case cold = "Cold engine temperature comparison"

    var id: Self { self }
    var pids: [String] {
      switch self {
      case .pedal: return ["49", "4A"]
      case .throttle: return ["4C", "11"]
      case .cold: return ["05", "0F"]
      }
    }

    func label(for pid: String) -> String {
      switch pid {
      case "49": return "Pedal position D"
      case "4A": return "Pedal position E"
      case "4C": return "Commanded throttle actuator"
      case "11": return "Measured throttle position"
      case "05": return "Coolant temperature"
      default: return "Intake air temperature"
      }
    }
  }

  struct Capture: Decodable {
    let time: String
    let readings: [SensorEvidence.Reading]
  }

  struct Result: Identifiable {
    let source, pid: String
    let before, after: SensorEvidence.Reading?
    var id: String { source + pid }

    var change: Double? {
      guard let before, let after, let rest = before.value, let pressed = after.value,
        let restTime = before.time.flatMap(ComponentComparison.timestamp),
        let pressedTime = after.time.flatMap(ComponentComparison.timestamp),
        restTime < pressedTime
      else { return nil }
      return pressed - rest
    }

    var verdict: String {
      guard let change else { return "Missing comparable readings" }
      if change > 0 { return "Increase observed" }
      if change < 0 { return "Decrease observed" }
      return "No change observed"
    }
  }

  struct Temperatures: Identifiable {
    let source: String
    let coolant, intake: SensorEvidence.Reading?
    var id: String { source }

    var difference: Double? {
      guard let coolant = coolant?.value, let intake = intake?.value else { return nil }
      return coolant - intake
    }
  }

  static func timestamp(_ value: String) -> Date? {
    (try? Date.ISO8601FormatStyle(includingFractionalSeconds: true).parse(value))
      ?? (try? Date.ISO8601FormatStyle().parse(value))
  }

  static func compare(_ before: Capture, _ after: Capture, check: Check) -> [Result] {
    let readings = (before.readings + after.readings).filter { check.pids.contains($0.pid) }
    return Dictionary(grouping: readings, by: \.source).keys.sorted().flatMap { source in
      check.pids.compactMap { pid -> Result? in
        guard check == .throttle || readings.contains(where: { $0.source == source && $0.pid == pid })
        else { return nil }
        return Result(
          source: source, pid: pid, before: reading(before, source: source, pid: pid, unit: "%"),
          after: reading(after, source: source, pid: pid, unit: "%"))
      }
    }
  }

  static func temperatures(_ capture: Capture) -> [Temperatures] {
    let readings = capture.readings.filter { Check.cold.pids.contains($0.pid) }
    return Set(readings.map(\.source)).sorted().map { source in
      Temperatures(
        source: source, coolant: reading(capture, source: source, pid: "05", unit: "°C"),
        intake: reading(capture, source: source, pid: "0F", unit: "°C"))
    }
  }

  private static func reading(
    _ capture: Capture, source: String, pid: String, unit: String
  ) -> SensorEvidence.Reading? {
    capture.readings.first {
      $0.source == source && $0.pid == pid && $0.unit == unit && $0.status == "replied"
        && $0.value?.isFinite == true && $0.time.flatMap(timestamp) != nil
    }
  }
}
