import Foundation

enum TripProfile: String, CaseIterable {
  case road = "Road signals"
  case fuel = "Fuel diagnostics"
  case combined = "Road + fuel"

  var arguments: [String] {
    switch self {
    case .road: []
    case .fuel: ["--fuel-diagnostics"]
    case .combined: ["--combined"]
    }
  }
}

struct TripSample: Decodable {
  let status, timestamp_utc: String
  let speed_elapsed_s, rpm_elapsed_s, load_elapsed_s, fuel_elapsed_s: Double?
  let elapsed_s: Double
  let speed_kph, fuel_rate_lph, maf_gps, rpm, load_pct: Double?
  let fuel_system_1, fuel_system_2: String?
  let coolant_c, short_trim_b1_pct, long_trim_b1_pct: Double?
  let intake_c, throttle_pct, oxygen_2_voltage_v, oxygen_1_equivalence_ratio: Double?
  let signal_status: [String: String]?
  let message: String?
  var measured: Bool { status == "ok" || status == "partial" }
  var timestamp: Date? {
    (try? Date(timestamp_utc, strategy: .iso8601.time(includingFractionalSeconds: true)))
      ?? (try? Date(timestamp_utc, strategy: .iso8601))
  }
}

struct TripLive {
  var source = ""
  var state = "Ready"
  var profile = TripProfile.road
  private(set) var latest: TripSample?
  private(set) var lastVehicleReading: Date?
  private(set) var recent: [TripSample] = []
  private(set) var distanceKm = 0.0
  private(set) var coveredSeconds = 0.0
  private(set) var stoppedRunningSeconds = 0.0
  private(set) var rpmCoverage = 0.0
  private(set) var samples = 0

  mutating func receive(_ row: TripSample) {
    recent.removeAll { $0.elapsed_s < row.elapsed_s - 60 }
    recent.append(row)
    if row.measured {
      samples += 1
      if row.signal_status?.values.contains("replied") == true
        || [row.speed_kph, row.rpm, row.load_pct, row.maf_gps, row.fuel_rate_lph,
            row.coolant_c, row.short_trim_b1_pct, row.long_trim_b1_pct].contains(where: { $0 != nil }) {
        lastVehicleReading = row.timestamp
      }
      if let prev = latest, prev.measured {
        let speedStart = prev.speed_elapsed_s ?? prev.elapsed_s
        let speedEnd = row.speed_elapsed_s ?? row.elapsed_s
        let dt = speedEnd - speedStart
        if dt > 0 && dt <= 5, let a = prev.speed_kph, let b = row.speed_kph {
          coveredSeconds += dt
          distanceKm += (a + b) / 2 * dt / 3600
          if let x = prev.rpm, let y = row.rpm {
            let rpmStart = prev.rpm_elapsed_s ?? prev.elapsed_s
            let rpmEnd = row.rpm_elapsed_s ?? row.elapsed_s
            let overlap = min(speedEnd, rpmEnd) - max(speedStart, rpmStart)
            if overlap > 0 && rpmEnd - rpmStart <= 5 {
              rpmCoverage += overlap
              if a == 0 && b == 0 && x > 0 && y > 0 { stoppedRunningSeconds += overlap }
            }
          }
        }
      }
    }
    latest = row
  }
}
