import SwiftUI

struct TripView: View {
  @ObservedObject var store: CaseStore
  private typealias LocalState<T> = SwiftUI.State<T>
  @LocalState private var source = ""
  @LocalState private var profile = TripProfile.combined
  @LocalState private var fuelFolder: URL?
  @AppStorage("TripMetricUnits") private var metric = false
  private var data: CaseData? { store.data }
  private func value(_ number: Double?, _ unit: String) -> String {
    number.map { $0.formatted(.number.precision(.fractionLength(0...2))) + " " + unit } ?? "—"
  }
  private var recorder: some View {
    let live = store.liveTrip
    return VStack(alignment: .leading, spacing: 8) {
      HStack {
        Text("Trip recorder").font(.headline)
        Spacer()
        Picker("Units", selection: $metric) {
          Text("US").tag(false)
          Text("Metric").tag(true)
        }
        .pickerStyle(.segmented).frame(width: 120)
      }
      Picker(
        "Recording",
        selection: Binding(
          get: { store.tripActive ? live.profile : profile },
          set: { profile = $0 }
        )
      ) {
        ForEach(TripProfile.allCases, id: \.self) { Text($0.rawValue).tag($0) }
      }.pickerStyle(.segmented).disabled(store.tripActive)
      Picker(
        "OBD responder",
        selection: Binding(get: { store.tripActive ? live.source : source }, set: { source = $0 })
      ) {
        Text("Select source").tag("")
        ForEach(store.tripSources, id: \.self) { Text($0).tag($0) }
      }.disabled(store.tripActive)
      if let saved = data?.discoveries.reversed().compactMap({ entry in
        entry.data.sources.first { $0.source_address == (store.tripActive ? live.source : source) }
      }).first {
        DisclosureGroup("Archived signal support") {
          ForEach(saved.signals.keys.sorted(), id: \.self) { key in
            Text(
              key + " · "
                + (saved.signals[key] ?? "unknown").replacingOccurrences(of: "_", with: " "))
          }
        }.font(.caption)
      }
      HStack {
        Button("Start while parked") { store.startTrip(source, profile: profile) }
          .disabled(store.busy || store.adapters != 1 || !store.tripSources.contains(source))
        Button("Stop and save") { store.stopTrip() }.disabled(
          !store.tripActive || store.tripStopping)
      }
      if store.tripSources.isEmpty {
        Text("Read a parked emissions snapshot to identify a responder.").font(.caption)
      }
      Text(live.source.isEmpty ? live.state : live.source + " · " + live.state).foregroundStyle(
        .cyan)
      if let row = live.latest {
        Text(live.profile.rawValue + " · " + row.timestamp_utc)
          .font(.system(.caption, design: .monospaced))
        if store.tripActive {
          TimelineView(.periodic(from: .now, by: 1)) { clock in
            if let time = row.timestamp, clock.date.timeIntervalSince(time) > 5 {
              Text("Last update more than 5 s ago").foregroundStyle(.orange)
            }
          }
        }
        if row.measured && live.profile != .road {
          Grid(alignment: .leading, horizontalSpacing: 14) {
            GridRow {
              Text("Fuel system 1")
              Text(row.fuel_system_1 ?? missing(row, "03"))
            }
            GridRow {
              Text("Fuel system 2")
              Text(row.fuel_system_2 ?? missing(row, "03"))
            }
            GridRow {
              Text("Coolant")
              Text(
                row.coolant_c.map { value(metric ? $0 : $0 * 9 / 5 + 32, metric ? "°C" : "°F") }
                  ?? missing(row, "05"))
            }
            GridRow {
              Text("Short-term trim · bank 1")
              Text(row.short_trim_b1_pct.map { value($0, "%") } ?? missing(row, "06"))
            }
            GridRow {
              Text("Long-term trim · bank 1")
              Text(row.long_trim_b1_pct.map { value($0, "%") } ?? missing(row, "07"))
            }
          }.monospacedDigit()
        }
        if row.measured && live.profile == .combined {
          Grid(alignment: .leading, horizontalSpacing: 14) {
            GridRow {
              Text("Intake temperature")
              Text(row.intake_c.map { value(metric ? $0 : $0 * 9 / 5 + 32, metric ? "°C" : "°F") }
                ?? missing(row, "0F"))
            }
            GridRow {
              Text("Throttle position")
              Text(row.throttle_pct.map { value($0, "%") } ?? missing(row, "11"))
            }
            GridRow {
              Text("Oxygen sensor 2")
              Text(row.oxygen_2_voltage_v.map { value($0, "V") } ?? missing(row, "15"))
            }
            GridRow {
              Text("Oxygen sensor 1 · equivalence ratio")
              Text(row.oxygen_1_equivalence_ratio.map {
                $0.formatted(.number.precision(.fractionLength(3)))
              } ?? missing(row, "34"))
            }
          }.monospacedDigit()
        }
        if row.measured && live.profile != .fuel {
          Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 4) {
            GridRow {
              Text("Road speed")
              Text(
                value(row.speed_kph.map { metric ? $0 : $0 / 1.609344 }, metric ? "km/h" : "mph"))
            }
            GridRow {
              Text("Fuel rate")
              Text(value(row.fuel_rate_lph, "L/h"))
            }
            GridRow {
              Text("Engine speed")
              Text(value(row.rpm, "rpm"))
            }
            GridRow {
              Text("Airflow")
              Text(value(row.maf_gps, "g/s"))
            }
            GridRow {
              Text("Calculated load")
              Text(value(row.load_pct, "%"))
            }
          }.monospacedDigit()
          Text("— means no reading this sample.").font(.caption).foregroundStyle(.secondary)
        }
      }
      if live.samples > 0 && live.profile != .fuel {
        Text(
          "Observed distance · "
            + value(
              live.coveredSeconds > 0
                ? (metric ? live.distanceKm : live.distanceKm / 1.609344) : nil,
              metric ? "km" : "mi"))
        Text(
          "Speed coverage · " + value(live.coveredSeconds, "s")
            + "   ·   Stopped with engine running · "
            + value(live.rpmCoverage > 0 ? live.stoppedRunningSeconds : nil, "s")
        ).font(.caption)
      }
      if let fuelFolder {
        Button("Show saved fuel recordings") { NSWorkspace.shared.open(fuelFolder) }
      }
    }.task(id: store.tripActive) {
      struct Settings: Decodable { let archive: String }
      guard let path = try? store.resourcePath("case-path") else { return }
      let file = URL(fileURLWithPath: path)
      guard let bytes = try? Data(contentsOf: file),
        let settings = try? JSONDecoder().decode(Settings.self, from: bytes)
      else { return }
      let folder = URL(
        fileURLWithPath: settings.archive, relativeTo: file.deletingLastPathComponent()
      )
      .standardizedFileURL.appendingPathComponent("fuel-diagnostics", isDirectory: true)
      fuelFolder = FileManager.default.fileExists(atPath: folder.path) ? folder : nil
    }
  }

  private func missing(_ row: TripSample, _ pid: String) -> String {
    row.signal_status?[pid]?.replacingOccurrences(of: "_", with: " ") ?? "—"
  }

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 12) {
        Text("Trip efficiency").font(.title2.bold())
        recorder
        Divider()
        if let data {
          TripArchive(data: data)
        }
      }.frame(maxWidth: .infinity, alignment: .leading).padding().textSelection(.enabled)
    }
  }
}

struct TripArchive: View {
  let data: CaseData
  var selected: CaseData.Trip? = nil
  @AppStorage("TripMetricUnits") private var metric = false

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      if data.trips.isEmpty && data.fills.isEmpty {
        Text("No saved drives yet.").foregroundStyle(.secondary)
      }
      ForEach(Array((selected.map { [$0] } ?? Array(data.trips.reversed())).enumerated()), id: \.offset) { _, trip in
        let summary = trip.summary
        GroupBox {
          VStack(alignment: .leading, spacing: 7) {
            Text(trip.title).font(.headline)
            if summary.covered_s > 0 {
              let distance = metric ? summary.distance_km : summary.distance_km / 1.609344
              Text("\(distance.formatted(.number.precision(.fractionLength(1)))) \(metric ? "km" : "mi") recorded")
            }
            if summary.recording_incomplete { Text("Partial recording").foregroundStyle(.secondary) }
            if let mpg = summary.us_mpg {
              Text("\(mpg.formatted(.number.precision(.fractionLength(1)))) US MPG")
            }
            DisclosureGroup("Recording details") {
              VStack(alignment: .leading, spacing: 5) {
                Text(trip.name).textSelection(.enabled)
                Text("Speed coverage  \(summary.covered_s.formatted()) s   ·   Fuel coverage  \(summary.fuel_covered_s.formatted()) s")
                if summary.us_mpg == nil { Text("Trip MPG unavailable") }
                if summary.skipped_s > 0 { Text("Excluded gaps  \(summary.skipped_s.formatted()) s") }
                TripSpeedBands(summary: summary)
              }.font(.callout)
            }
          }.frame(maxWidth: .infinity, alignment: .leading)
        }
      }
      if selected == nil && !data.fills.isEmpty {
        Text("Between fill-ups").font(.headline)
        ForEach(Array(data.fills.enumerated()), id: \.offset) { _, fill in
          Text(
            "\(fill.start_mi.formatted())–\(fill.end_mi.formatted()) mi  ·  \(fill.us_gallons.formatted()) US gal  ·  \(fill.us_mpg.formatted(.number.precision(.fractionLength(1)))) US MPG"
          )
        }
      }
    }.frame(maxWidth: .infinity, alignment: .leading)
  }
}
