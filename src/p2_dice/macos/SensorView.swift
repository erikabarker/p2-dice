import SwiftUI

private typealias SensorSheetState<Value> = SwiftUI.State<Value>

struct SensorView: View {
  @ObservedObject var store: CaseStore
  var tracedParts: Set<String> = []
  var openCircuit: ((String) -> Void)?
  private static let circuitsByPID = ["10": "7/17", "49": "7/51", "4A": "7/51", "11": "6/120", "4C": "6/120"]
  @AppStorage("TripMetricUnits") private var metric = false
  @SensorSheetState private var componentTest = false

  private func display(_ value: Double, unit: String) -> String {
    let amount: Double
    let displayedUnit: String
    switch (metric, unit) {
    case (false, "°C"): (amount, displayedUnit) = (value * 1.8 + 32, "°F")
    case (false, "km/h"): (amount, displayedUnit) = (value / 1.609344, "mph")
    default: (amount, displayedUnit) = (value, unit)
    }
    return "\(amount.formatted(.number.precision(.fractionLength(0...3)))) \(displayedUnit)"
  }


  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Sensors").font(.title2.bold())
        Spacer()
        Button("Component tests…") { componentTest = true }
          .sheet(isPresented: $componentTest) { ComponentTest(store: store) }
        Button("Read sensors", systemImage: "waveform.path.ecg") { store.run("native-sensors") }
          .disabled(store.busy || store.tripActive)
      }.padding([.horizontal, .top])
      if (store.data?.sensor_evidence ?? []).isEmpty {
        ContentUnavailableView("No saved sensor readings", systemImage: "gauge.with.dots.needle.50percent",
          description: Text("With the car parked and the dash on, connect DiCE to take a reading."))
      } else {
        List {
          ForEach(store.data?.sensor_evidence ?? [], id: \.source_file) { report in
            Section {
              if let error = report.error { Text(error).foregroundStyle(.secondary) }
              if report.readings.isEmpty && report.error == nil {
                Text("No responder supplied a readable support page.").foregroundStyle(.secondary)
              }
              let measured = report.readings.filter { $0.value != nil }
              ForEach(measured) { reading in
                LabeledContent {
                  if let value = reading.value {
                    Text(display(value, unit: reading.unit))
                      .font(.system(.body, design: .monospaced)).monospacedDigit()
                  }
                  if let part = Self.circuitsByPID[reading.pid], tracedParts.contains(part), let openCircuit {
                    Button("Circuit " + part, systemImage: "point.3.connected.trianglepath.dotted") {
                      openCircuit(part)
                    }.buttonStyle(.link)
                  }
                } label: {
                  Text(reading.label)
                  Text("Responder \(reading.source) · PID \(reading.pid)")
                }.help(reading.time ?? report.time)
              }
              let remaining = report.readings.filter { $0.value == nil }
              if !remaining.isEmpty {
                DisclosureGroup("Unavailable signals (\(remaining.count))") {
                  ForEach(remaining) { reading in
                    LabeledContent("\(reading.label) · \(reading.source)",
                      value: reading.status.replacingOccurrences(of: "_", with: " "))
                  }
                }.foregroundStyle(.secondary)
              }
            } header: {
              let title = report.status == "trip_sample" ? "Saved trip sample" : "Parked sensor read"
              if let date = try? Date(report.time, strategy: .iso8601.time(includingFractionalSeconds: true)) {
                Text("\(title) · \(date.formatted(date: .abbreviated, time: .standard))")
              } else { Text("\(title) · \(report.time)") }
            }
          }
        }
      }
    }
  }
}


struct SensorSources: View {
  let reports: [SensorEvidence]
  @AppStorage("TripMetricUnits") private var metric = false
  @SensorSheetState private var componentTest = false

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      Picker("Display units", selection: $metric) {
        Text("US").tag(false)
        Text("Metric").tag(true)
      }.pickerStyle(.segmented)
      ForEach(reports, id: \.source_file) { report in
        Text(report.source_file).font(.caption.monospaced())
          .foregroundStyle(.secondary).textSelection(.enabled)
        ForEach(report.readings.filter { !($0.raw ?? []).isEmpty }) { reading in
          DisclosureGroup("\(reading.source) · \(reading.label)") {
            VStack(alignment: .leading, spacing: 3) {
              if let time = reading.time { Text(time) }
              Text((reading.raw ?? []).joined(separator: "\n"))
            }.font(.caption.monospaced()).textSelection(.enabled)
          }
        }
      }
    }.frame(maxWidth: .infinity, alignment: .leading)
  }
}
