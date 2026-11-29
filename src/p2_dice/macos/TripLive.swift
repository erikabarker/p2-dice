import Foundation

struct TripSample: Decodable {
  let status, timestamp_utc: String
  let elapsed_s: Double
  let speed_kph, fuel_rate_lph, maf_gps, rpm, load_pct: Double?
  let fuel_system_1, fuel_system_2: String?
  let coolant_c, short_trim_b1_pct, long_trim_b1_pct: Double?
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
  var fuelDiagnostics = false
  private(set) var latest: TripSample?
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
      if let prev = latest, prev.measured {
        let dt = row.elapsed_s - prev.elapsed_s
        if dt > 0 && dt <= 5, let a = prev.speed_kph, let b = row.speed_kph {
          coveredSeconds += dt
          distanceKm += (a + b) / 2 * dt / 3600
          if let x = prev.rpm, let y = row.rpm {
            rpmCoverage += dt
            if a == 0 && b == 0 && x > 0 && y > 0 { stoppedRunningSeconds += dt }
          }
        }
      }
    }
    latest = row
  }
}
