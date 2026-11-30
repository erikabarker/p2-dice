import Foundation

@main struct TripLiveCheck {
  static func main() throws {
    func sample(_ text: String) throws -> TripSample {
      try JSONDecoder().decode(TripSample.self, from: Data(text.utf8))
    }
    var live = TripLive()
    for text in [
      #"{"status":"support","timestamp_utc":"2026-01-01T00:00:00Z","elapsed_s":0}"#,
      #"{"status":"partial","timestamp_utc":"2026-01-01T00:00:01Z","elapsed_s":1,"speed_kph":0,"rpm":800}"#,
      #"{"status":"partial","timestamp_utc":"2026-01-01T00:00:03Z","elapsed_s":3,"speed_kph":0,"rpm":800}"#,
      #"{"status":"ok","timestamp_utc":"2026-01-01T00:00:04.000000+00:00","elapsed_s":4,"speed_kph":72,"fuel_rate_lph":5}"#,
      #"{"status":"partial","timestamp_utc":"2026-01-01T00:00:15Z","elapsed_s":15,"speed_kph":90}"#,
      #"{"status":"partial","timestamp_utc":"2026-01-01T00:00:16Z","elapsed_s":16,"rpm":700}"#,
    ] {
      let row = try sample(text)
      precondition(row.timestamp != nil)
      live.receive(row)
    }
    precondition(live.coveredSeconds == 3 && live.rpmCoverage == 2)
    precondition(live.stoppedRunningSeconds == 2 && abs(live.distanceKm - 0.01) < 1e-8)
    precondition(live.samples == 5 && live.latest?.speed_kph == nil)
    let previousReading = live.lastVehicleReading
    precondition(previousReading != nil)
    live.receive(try sample(#"{"status":"partial","timestamp_utc":"2026-01-01T00:00:21Z","elapsed_s":21,"signal_status":{"0D":"unanswered"}}"#))
    precondition(live.lastVehicleReading == previousReading)
    var combined = TripLive(profile: .combined)
    for text in [
      #"{"status":"partial","timestamp_utc":"2026-01-01T00:00:07Z","elapsed_s":7,"speed_elapsed_s":1,"speed_kph":50}"#,
      #"{"status":"partial","timestamp_utc":"2026-01-01T00:00:10Z","elapsed_s":10,"speed_elapsed_s":8,"speed_kph":50}"#,
    ] { combined.receive(try sample(text)) }
    precondition(combined.coveredSeconds == 0 && combined.distanceKm == 0)
    var stopped = TripLive(profile: .combined)
    for text in [
      #"{"status":"partial","timestamp_utc":"2026-01-01T00:00:02Z","elapsed_s":2,"speed_elapsed_s":1,"rpm_elapsed_s":1.5,"speed_kph":0,"rpm":800}"#,
      #"{"status":"partial","timestamp_utc":"2026-01-01T00:00:08Z","elapsed_s":8,"speed_elapsed_s":5,"rpm_elapsed_s":7,"speed_kph":0,"rpm":800}"#,
    ] { stopped.receive(try sample(text)) }
    precondition(stopped.coveredSeconds == 4 && stopped.rpmCoverage == 0 && stopped.stoppedRunningSeconds == 0)
    print("Partial samples, distance, stationary RPM evidence, UTC and gaps verified")
  }
}
