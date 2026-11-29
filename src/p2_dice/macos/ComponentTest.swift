import SwiftUI

private typealias FieldState<Value> = SwiftUI.State<Value>

struct ComponentTest: View {
  @ObservedObject var store: CaseStore
  @Environment(\.dismiss) private var dismiss
  @FieldState private var check = ComponentComparison.Check.cold
  @FieldState private var archive: [Recording] = []
  @FieldState private var rest = ""
  @FieldState private var pressed = ""
  @FieldState private var temperatures = ""
  @FieldState private var coldContext = false
  @FieldState private var currentCapture: (position: Position, previous: String?)?
  @FieldState private var archiveError: String?

  private enum Position { case released, pressed, cold }

  private struct Recording: Identifiable {
    let id: String
    let capture: ComponentComparison.Capture
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Component tests").font(.title2.bold())
        Spacer()
        Button("Done") { dismiss() }.keyboardShortcut(.cancelAction)
      }
      Picker("Comparison", selection: $check) {
        ForEach(ComponentComparison.Check.allCases) { Text($0.rawValue).tag($0) }
      }
      Text("Park, turn the key to II and leave the engine off.")
      if check == .cold {
        Text("Capture both temperatures. An overnight rest with the engine off gives a cold-soak comparison.")
        Button("Capture temperatures") { capture(.cold) }.disabled(!canCapture)
      } else {
        if let report = availability {
          Text("Latest recorded signals · \(report.time)")
            .font(.caption).foregroundStyle(.secondary)
          Text(report.signals).font(.caption).foregroundStyle(.secondary)
        }
        Text("Capture once with the pedal released, then once while holding it down. Hold each position until its read finishes.")
        HStack {
          Button("Capture released") { capture(.released) }.disabled(!canCapture)
          Button("Capture pressed") { capture(.pressed) }.disabled(!canCapture)
        }
      }
      if currentCapture != nil {
        ProgressView("Reading parked sensors…").controlSize(.small)
      } else if store.adapters != 1 {
        Text(store.connectionLabel).foregroundStyle(.secondary)
      }
      if let archiveError {
        Text(archiveError).foregroundStyle(.secondary).textSelection(.enabled)
      }
      if archive.isEmpty {
        Text("No saved parked sensor captures.").foregroundStyle(.secondary)
      } else if check == .cold {
        recordingPicker("Temperature capture", selection: $temperatures)
        temperatureResults
      } else {
        recordingPicker("Pedal released", selection: $rest)
        recordingPicker("Pedal pressed", selection: $pressed)
        pairedResults
      }
      Spacer(minLength: 0)
      Text(comparisonScope).font(.footnote).foregroundStyle(.secondary)
    }
    .padding(20)
    .frame(width: 620, height: 480)
    .onAppear {
      loadArchive()
      temperatures = archive.first(where: { recording in
        ComponentComparison.temperatures(recording.capture).contains { $0.difference != nil }
      })?.id ?? ""
    }
    .onChange(of: store.busy) { _, busy in if !busy { finishCapture() } }
    .onChange(of: temperatures) { _, _ in coldContext = false }
  }

  private var canCapture: Bool { store.adapters == 1 && !store.busy }

  private var availability: (time: String, signals: String)? {
    let reports = (store.data?.sensor_evidence ?? []).map { ($0.time, $0.readings) }
    let archived = archive.map { ($0.capture.time, $0.capture.readings) }
    guard let (time, readings) = (reports + archived).first(where: { _, readings in
      readings.contains { check.pids.contains($0.pid) }
    }) else { return nil }
    let signals = check.pids.map { pid in
      let rows = readings.filter { $0.pid == pid }
      let status: String
      if rows.contains(where: { $0.value != nil }) {
        status = "read"
      } else if !rows.isEmpty && rows.allSatisfy({ $0.status == "not_advertised" }) {
        status = "not advertised"
      } else {
        status = "no reading"
      }
      return "PID \(pid) \(status)"
    }
    return (time, signals.joined(separator: " · "))
  }

  private var comparisonScope: String {
    switch check {
    case .pedal:
      return "This compares the ECU’s reported pedal position. Throttle-plate movement and fault isolation require separate evidence."
    case .throttle:
      return "Compare the changes reported by the same ECU. Tracking time requires a separate, simultaneous measurement."
    case .cold:
      return "The difference describes the temperatures the ECU reported. Interpretation depends on the recorded cold-soak conditions."
    }
  }

  private func capture(_ position: Position) {
    store.run("native-sensors")
    if store.busy { currentCapture = (position, archive.first?.id) }
  }

  private func finishCapture() {
    loadArchive()
    guard let current = currentCapture else { return }
    currentCapture = nil
    guard let newest = archive.first?.id, newest != current.previous else { return }
    switch current.position {
    case .released: rest = newest
    case .pressed: pressed = newest
    case .cold: temperatures = newest
    }
  }

  @ViewBuilder
  private var pairedResults: some View {
    if let before = archive.first(where: { $0.id == rest }),
      let after = archive.first(where: { $0.id == pressed })
    {
      if let first = ComponentComparison.timestamp(before.capture.time),
        let second = ComponentComparison.timestamp(after.capture.time), first < second
      {
        let results = ComponentComparison.compare(before.capture, after.capture, check: check)
        if results.isEmpty {
          Text("No readings for PIDs " + check.pids.joined(separator: " or ") + ".")
            .foregroundStyle(.secondary)
        } else {
          List(results) { result in
            VStack(alignment: .leading, spacing: 5) {
              Text("\(check.label(for: result.pid)) · \(result.source) · PID \(result.pid)").font(.headline)
              Text(result.verdict)
              if let delta = result.change {
                Text(signed(delta) + " percentage points")
              }
              reading("Released", result.before, file: before.id)
              reading("Pressed", result.after, file: after.id)
            }.textSelection(.enabled)
          }.listStyle(.plain)
        }
      } else {
        Text("Choose a released capture earlier than the pressed capture.").foregroundStyle(.secondary)
      }
    }
  }

  @ViewBuilder
  private var temperatureResults: some View {
    if let recording = archive.first(where: { $0.id == temperatures }) {
      Toggle("The vehicle sat overnight and the engine was off", isOn: $coldContext)
      let results = ComponentComparison.temperatures(recording.capture)
      if results.isEmpty {
        Text("No readings for coolant or intake air temperature.").foregroundStyle(.secondary)
      } else {
        List(results) { result in
          VStack(alignment: .leading, spacing: 5) {
            Text("Responder \(result.source)").font(.headline)
            reading("Coolant · PID 05", result.coolant, file: recording.id)
            reading("Intake air · PID 0F", result.intake, file: recording.id)
            if let difference = result.difference {
              Text("Coolant minus intake air · " + signed(difference) + " °C")
              Text(coldContext ? "Cold-soak conditions confirmed by the operator."
                : "Cold-soak conditions unconfirmed.").foregroundStyle(.secondary)
            } else {
              Text("Difference unavailable until the same responder reports both temperatures.")
                .foregroundStyle(.secondary)
            }
          }.textSelection(.enabled)
        }.listStyle(.plain)
      }
    }
  }

  private func signed(_ value: Double) -> String {
    (value > 0 ? "+" : "") + value.formatted(.number.precision(.fractionLength(0...3)))
  }

  private func recordingPicker(_ title: String, selection: Binding<String>) -> some View {
    Picker(title, selection: selection) {
      Text("Select capture").tag("")
      ForEach(archive) { item in Text(item.capture.time).tag(item.id) }
    }
  }

  private func reading(_ label: String, _ sample: SensorEvidence.Reading?, file: String) -> some View {
    VStack(alignment: .leading, spacing: 2) {
      if let value = sample?.value, let time = sample?.time {
        Text("\(label) · \(value.formatted(.number.precision(.fractionLength(0...3)))) \(sample?.unit ?? "") · \(time)")
      } else {
        Text("\(label) · Comparable reading unavailable")
      }
      Text(file).font(.caption).foregroundStyle(.secondary)
    }
  }

  private func loadArchive() {
    struct Settings: Decodable { let archive: String }
    do {
      let file = URL(fileURLWithPath: try store.resourcePath("case-path"))
      let decoder = JSONDecoder()
      let paths = try decoder.decode(Settings.self, from: Data(contentsOf: file))
      let directory = URL(fileURLWithPath: paths.archive, relativeTo: file.deletingLastPathComponent())
      let files = try FileManager.default.contentsOfDirectory(at: directory, includingPropertiesForKeys: nil)
      var unreadable: [String] = []
      archive = files.filter {
        $0.lastPathComponent.hasPrefix("sensors-") && $0.pathExtension == "json"
      }.sorted { $0.lastPathComponent > $1.lastPathComponent }.compactMap { file in
        do {
          let capture = try decoder.decode(ComponentComparison.Capture.self, from: Data(contentsOf: file))
          return Recording(id: file.lastPathComponent, capture: capture)
        } catch {
          unreadable.append(file.lastPathComponent)
          return nil
        }
      }
      archiveError = unreadable.isEmpty ? nil : "Could not read " + unreadable.joined(separator: ", ")
    } catch {
      archiveError = "Could not read parked sensor captures: " + error.localizedDescription
    }
  }
}
