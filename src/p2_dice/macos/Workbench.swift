import AppKit
import PDFKit
import QuickLook
import SwiftUI

private struct SignalReportSettings: Decodable { let signal_report: String? }

private typealias ViewState<Value> = SwiftUI.State<Value>

@main
struct XC70Workbench: App {
  @StateObject private var store = CaseStore()
  var body: some Scene {
    WindowGroup("XC70 Workbench") { Workbench(store: store) }
      .defaultSize(width: 1200, height: 760)
  }
}

struct SheetPage: Identifiable {
  let id = UUID()
  let url: URL
  let number: Int
}

struct FactoryPage: NSViewRepresentable {
  let sheet: SheetPage
  func makeNSView(context: Context) -> PDFView {
    let viewer = PDFView()
    viewer.autoScales = true
    viewer.displayMode = .singlePageContinuous
    viewer.document = PDFDocument(url: sheet.url)
    if let page = viewer.document?.page(at: sheet.number - 1) { viewer.go(to: page) }
    return viewer
  }
  func updateNSView(_ nsView: PDFView, context: Context) {}
}

struct Workbench: View {
  @ObservedObject var store: CaseStore
  @ViewState private var selected = "ECM"
  @ViewState private var mode = "Overview"
  @AppStorage("TripMetricUnits") private var metric = false
  @ViewState private var shoppingCode: String?
  private var shoppingPart: CaseData.Part? {
    store.data?.parts?.first { $0.code == shoppingCode } ?? store.data?.parts?.first
  }
  @ViewState private var partID: String?
  @ViewState private var partFilter = ""
  @ViewState private var componentSystem = ""
  @ViewState private var circuits: [String: FactoryCircuit] = [:]
  @ViewState private var circuitError: String?
  @ViewState private var tracedOnly = false
  @ViewState private var commands = false
  @ViewState private var scanStarted = false
  @ViewState private var driveHistory = false
  @ViewState private var selectedDrive: CaseData.Trip?
  @ViewState private var emissionsSummary = false
  @ViewState private var electricalChecks = false
  @ViewState private var electricalSearch = ""
  @ViewState private var driveReport: URL?
  @ViewState private var signalReport: URL?
  @ViewState private var signalPreview: URL?
  @ViewState private var mapRevision = 0
  @ViewState private var previousScan: Date?
  @ViewState private var previousEmissions: String?
  @ViewState private var scanFeedback = ""
  private var componentSystems: [String] {
    Set(store.data?.component_cases?.values.flatMap(\.systems) ?? []).sorted()
  }
  private var parts: [CaseData.Wiring.Component] {
    (store.data?.wiring?.components ?? []).filter {
      (!tracedOnly || circuits[$0.id] != nil)
        && ($0.matches(partFilter, dossier: store.data?.component_cases?[$0.id])
          || circuits[$0.id]?.name.localizedCaseInsensitiveContains(partFilter) == true
          || (!partFilter.isEmpty && circuits[$0.id]?.module.localizedCaseInsensitiveContains(partFilter) == true))
        && (componentSystem.isEmpty
          || store.data?.component_cases?[$0.id]?.systems.contains(componentSystem) == true)
    }
  }
  private var activePart: CaseData.Wiring.Component? {
    parts.first { $0.id == partID } ?? parts.first
  }
  @ViewState private var lampCode: String?
  @ViewState private var lampFilter = ""
  private var lamps: [CaseData.Lamp] {
    (store.data?.lighting ?? []).filter { lamp in
      lampFilter.isEmpty
        || [lamp.name, lamp.code, lamp.region].joined(separator: " ")
          .localizedCaseInsensitiveContains(lampFilter)
    }
  }
  private var activeLamp: CaseData.Lamp? { lamps.first { $0.code == lampCode } ?? lamps.first }
  @ViewState private var network = "All"
  @ViewState private var search = ""
  @ViewState private var provider = "codex"
  @ViewState private var question = ""
  @ViewState private var agent = false
  @ViewState private var shopReports: [ReportArchive.ShopReport] = []
  @ViewState private var shopReportError: String?
  @ViewState private var reports = false
  @ViewState private var repairs = false
  @ViewState private var probe = false
  @ViewState private var controllerRead = false
  @ViewState private var sheet: SheetPage?
  @ViewState private var replay: [String] = []
  @ViewState private var logFilter = ""
  @ViewState private var activityExpanded = false
  @ViewState private var scanResults = false
  @ViewState private var symptomEntry = false
  @ViewState private var symptom = ""
  @ViewState private var playback: Task<Void, Never>?
  @Environment(\.accessibilityReduceMotion) private var reducedMotion

  private var viewPicker: some View {
    Picker("Workspace", selection: $mode) {
      Text("Overview").tag("Overview")
      Text("Sensor readings & tests").tag("Sensors")
      Text("Live readings & trips").tag("Trips")
      Text("Vehicle map").tag("Vehicle plan")
      Text("Controllers").tag("Catalog")
      Text("Components & wiring").tag("Components")
      Text("Lighting").tag("Lighting")
      Text("Parts").tag("Parts")
    }
  }

  var body: some View {
    VStack(spacing: 0) {
      HStack(spacing: 12) {
        Label("2004 Volvo XC70", systemImage: "car.side").font(.title3.bold())
        Spacer()
        viewPicker.pickerStyle(.menu).fixedSize()
        if mode != "Overview" {
          Button("Overview") { mode = "Overview" }
        }
        Menu {
          Button("Scan parked car…") { controllerRead = true }.disabled(!canScan)
          if mode != "Overview" { Button("Electrical checks…") { openElectrical("") } }
          Button("Service commands…") { commands = true }
          Button("Repair history") { repairs = true }
          Button("Scan reports") { reports = true }
          Button("Refresh saved data") { store.run("native-refresh") }.disabled(store.busy)
          Button("Import diagnostic trace…") {
            let picker = NSOpenPanel()
            picker.title = "Choose a trace from this car"
            if picker.runModal() == .OK, let url = picker.url {
              store.run("native-import", [url.path])
            }
          }.disabled(store.busy)
          if store.parkedBridge != nil {
            Button("Recover interrupted scan") { beginScan(collect: true) }.disabled(store.busy)
          }
          Button("Check supported signals…") { probe = true }.disabled(store.busy)
          Toggle("Read emissions on connection", isOn: Binding(get: { store.armed }, set: { store.setArmed($0) })).disabled(store.busy)
          Button("Read emissions only") { store.beginSession() }.disabled(store.busy || store.adapters != 1)
        } label: { Label("Tools", systemImage: "wrench.and.screwdriver") }
          .menuStyle(.borderlessButton).fixedSize().accessibilityLabel("More tools")
      }.padding()
      Divider()
      if let error = store.loadError {
        Text("Case data unavailable · \(error)").foregroundStyle(.orange).textSelection(.enabled)
          .padding(7)
      }
      if mode == "Overview" {
        overview
      } else {
      HSplitView {
        VStack(spacing: 0) {
          if mode == "Vehicle plan" {
            HStack {
              Text("Vehicle network").font(.title3.bold())
              Spacer()
              Button("Scan results") {
                reloadShopHistory()
                scanResults = true
              }.disabled(store.data == nil)
              Picker("Network", selection: $network) {
                ForEach(["All", "High-speed", "Low-speed"], id: \.self) { Text($0) }
              }.frame(width: 180)
            }.padding(.horizontal).padding(.top, 12)
            VehiclePlan(selection: $selected, captures: store.data?.captures ?? [], filter: network)
            HStack(spacing: 12) {
              Text("← FRONT")
              Text("● High-speed").foregroundStyle(.orange)
              Text("● Low-speed").foregroundStyle(.cyan)
              Spacer()
              Text("Functional links · approximate locations")
            }.font(.caption).padding(.horizontal).padding(.bottom, 10)
          } else if mode == "Parts" {
            PartsList(rows: store.data?.parts ?? [], selected: shoppingPart?.code) {
              shoppingCode = $0
            }
          } else if mode == "Components" {
            Toggle("Only show traced pin connections", isOn: $tracedOnly)
              .padding(.horizontal).padding(.top, 10).frame(maxWidth: .infinity, alignment: .leading)
              .disabled(circuits.isEmpty)
            if let circuitError { Text(circuitError).font(.caption).foregroundStyle(.orange) }
            ComponentList(
              parts: parts, selected: activePart?.id, circuits: circuits, systems: componentSystems,
              system: $componentSystem, query: $partFilter
            ) {
              partID = $0
            }
          } else if mode == "Lighting" {
            DashPhotoPanel(warnings: store.data?.lamp_warnings ?? [], busy: store.busy) { warning in
              store.run("native-lamp-warning", [warning.rawValue])
            }
            LampList(rows: lamps, selected: activeLamp?.code, filter: $lampFilter) { lampCode = $0 }
          } else if mode == "Sensors" {
            SensorView(store: store, tracedParts: Set(circuits.keys)) { part in
              partFilter = ""
              componentSystem = ""
              tracedOnly = false
              partID = part
              mode = "Components"
            }
          } else if mode == "Trips" {
            TripView(store: store)
          } else {
            TextField("Filter controllers and functions", text: $search).textFieldStyle(
              .roundedBorder
            ).padding()
            List {
              ForEach(
                (store.data?.modules ?? []).filter {
                  search.isEmpty
                    || ([$0.code, $0.name, $0.system] + $0.reads + $0.controls).joined(
                      separator: " "
                    ).localizedCaseInsensitiveContains(search)
                }
              ) { item in
                Button {
                  selected = item.code
                } label: {
                  HStack {
                    Text(item.code).font(.system(.body, design: .monospaced).bold()).frame(
                      width: 62, alignment: .leading
                    ).foregroundStyle(.cyan)
                    Text(item.name)
                    Spacer()
                    if selected == item.code { Image(systemName: "checkmark") }
                  }.contentShape(Rectangle())
                }.buttonStyle(.plain)
              }
            }
          }
          Divider()
          DisclosureGroup("Activity log", isExpanded: $activityExpanded) {
            activity.frame(height: 150)
          }.padding(.horizontal, 10).padding(.vertical, 5)
        }.frame(minWidth: 435)
        ScrollView {
          Group {
            if mode == "Parts" {
              if let part = shoppingPart {
                OfferInspector(part: part, busy: store.busy) {
                  store.run("native-prices", [part.code])
                }
              }
            } else if mode == "Sensors" {
              SensorSources(reports: store.data?.sensor_evidence ?? [])
            } else if mode == "Trips" {
              TripTrend(samples: store.liveTrip.recent, metric: metric)
            } else if mode == "Components" {
              if let part = activePart, let wiring = store.data?.wiring {
                ComponentInspector(
                  part: part, wiring: wiring, dossier: store.data?.component_cases?[part.id],
                  circuit: circuits[part.id], busy: store.busy,
                  record: { kind, note in
                    store.run("native-component", [part.id, kind, note])
                  }
                ) { sheet = $0 }.id(part.id)
              }
            } else if mode == "Lighting" {
              if let lamp = activeLamp {
                ForEach((store.data?.parts ?? []).filter { $0.applies_to.contains(lamp.code) }) {
                  part in
                  Button("Buying options · " + part.name) {
                    shoppingCode = part.code
                    mode = "Parts"
                  }
                }
                LampInspector(
                  lamp: lamp, manual: store.data?.wiring?.source.factoryManual, busy: store.busy,
                  record: { store.run("native-lamp", [lamp.code, $0]) }
                ) {
                  sheet = $0
                }
              }
            } else {
              inspector
            }
          }.padding(16).frame(maxWidth: .infinity, alignment: .leading)
          Button("Ask about this view…") { agent = true }.padding(.bottom, 12)
        }
        .frame(minWidth: 240, idealWidth: 295, maxWidth: 390)
      }
      }
    }
    .quickLookPreview($signalPreview)
    .sheet(isPresented: $electricalChecks) {
      ElectricalChecks(store: store, initialSearch: electricalSearch)
    }
    .sheet(isPresented: $emissionsSummary) {
      VStack(alignment: .leading, spacing: 12) {
        HStack {
          Text("Parked emissions check").font(.title2.bold())
          Spacer()
          Button("Done") { emissionsSummary = false }
        }
        if let attempt = store.data?.last_parked_session {
          Text(caseTimestamp(attempt.time)?.formatted() ?? attempt.time).foregroundStyle(.secondary)
          Text(attempt.summary).textSelection(.enabled)
        }
      }.padding(20).frame(minWidth: 440)
    }
    .sheet(isPresented: $driveHistory) {
      VStack(alignment: .leading, spacing: 12) {
        HStack {
          Text(selectedDrive == nil ? "Saved drives" : "Drive recording").font(.title2.bold())
          Spacer()
          Button("Done") { driveHistory = false }
        }
        ScrollView { if let data = store.data { TripArchive(data: data, selected: selectedDrive) } }
      }.padding(20).frame(minWidth: 500, minHeight: 400)
    }
    .sheet(isPresented: $commands) { ServiceCommands(store: store) }
    .sheet(isPresented: $repairs) { RepairsView(settings: { try store.resourcePath("case-path") }) }
    .sheet(isPresented: $reports) { ScanReports(settings: { try store.resourcePath("case-path") }) }
    .alert("Scan your parked car?", isPresented: $controllerRead) {
      Button("Cancel", role: .cancel) {}
      Button("Start scan") { beginScan() }
    } message: {
      Text(store.parkedBridge != nil
        ? "Turn the key to II and leave the engine off. The reader will save each controller’s reply."
        : "This installation can read engine emissions. Turn the key to II and leave the engine off.")
    }
    .background(Color(red: 0.105, green: 0.125, blue: 0.155))
    .preferredColorScheme(.dark).frame(minWidth: 750, minHeight: 510)
    .task {
      store.reload()
      do { circuits = try FactoryCircuit.load(beside: store.resourcePath("case-path")) }
      catch { circuitError = "Could not load traced circuits: " + error.localizedDescription }
      store.startMonitor()
    }
    .onReceive(store.$data) { data in
      if data != nil {
        mapRevision += 1
        reloadShopHistory()
      }
      if let path = try? store.resourcePath("case-path") {
        let settings = URL(fileURLWithPath: path)
        driveReport = data?.lastDrive?.reportURL(settings: settings)
        let metadata = (try? Data(contentsOf: settings)).flatMap { try? JSONDecoder().decode(SignalReportSettings.self, from: $0) }
        signalReport = metadata?.signal_report.flatMap {
          MapFinding.Source(title: "Unresolved readings", path: $0).previewURL(in: settings.deletingLastPathComponent())
        }
      }
    }
    .onChange(of: store.busy) { _, busy in
      guard scanStarted && !busy else { return }
      scanStarted = false
      if let date = store.lastControllerRead?.started_at, date != previousScan || store.returnedAdapterForScan == date {
        reloadShopHistory()
        scanResults = true
      } else if let time = store.data?.last_parked_session?.time, time != previousEmissions {
        scanFeedback = store.data?.last_parked_session?.summary ?? "Emissions report saved."
      } else {
        scanFeedback = "No new scan was saved. Open Activity log for the reader’s response."
        activityExpanded = true
      }
    }
    .onDisappear { playback?.cancel() }
    .alert("Read OBD support while parked?", isPresented: $probe) {
      Button("Cancel", role: .cancel) {}
      Button("Read signals") { store.run("native-discover") }
    } message: {
      Text(
        "Connect DiCE to the parked vehicle and Mac. Turn the key to position II with the engine off. This reads supported OBD signals."
      )
    }
    .sheet(item: $sheet) { item in
      VStack {
        HStack {
          Text(item.url == driveReport ? "Drive findings" : "Factory manual · PDF page \(item.number)")
          Spacer()
          Button("Done") { sheet = nil }
        }.padding()
        FactoryPage(sheet: item)
      }.frame(minWidth: 650, minHeight: 540)
    }
    .sheet(isPresented: $agent) { agentPanel }
    .sheet(isPresented: $scanResults) {
      if let data = store.data {
        ModuleScanResults(data: data, reports: shopReports, reportError: shopReportError,
                          lastControllerRead: store.lastControllerRead,
                          recordDrive: postScanRecordingSource.map { source in
                            {
                              guard postScanRecordingSource == source else { return "Recorder did not start. Check the DiCE connection." }
                              store.startTrip(source, profile: .combined)
                              guard store.tripActive else {
                                return store.liveTrip.state.hasPrefix("Could not start") ? store.liveTrip.state
                                  : "Recorder did not start. Check the DiCE connection."
                              }
                              scanResults = false
                              mode = "Overview"
                              return nil
                            }
                          })
      }
    }
    .sheet(isPresented: $symptomEntry) {
      VStack(alignment: .leading, spacing: 12) {
        Text("Report a vehicle symptom").font(.headline)
        TextField("What happened, and under what conditions?", text: $symptom, axis: .vertical)
          .textFieldStyle(.roundedBorder).lineLimit(2...5)
        if symptom.trimmingCharacters(in: .whitespacesAndNewlines).count > 600 {
          Text("Use 600 characters or fewer.").font(.caption)
        }
        HStack {
          Button("Cancel", role: .cancel) { symptomEntry = false }
          Spacer()
          Button("Save vehicle report") {
            store.run("native-symptom", [symptom.trimmingCharacters(in: .whitespacesAndNewlines)])
            symptomEntry = false
          }.disabled(
            store.busy
              || !(1...600).contains(symptom.trimmingCharacters(in: .whitespacesAndNewlines).count))
        }
      }.padding(20).frame(width: 420)
    }
  }
  private func beginScan(collect: Bool = false) {
    previousScan = store.lastControllerRead?.started_at
    previousEmissions = store.data?.last_parked_session?.time
    scanFeedback = ""
    scanStarted = true
    if collect || store.parkedBridge != nil { store.run(collect ? "parked-collect" : "parked-controller-read") }
    else { store.beginSession() }
    if !store.busy {
      scanStarted = false
      scanFeedback = "Scan did not start. Check the DiCE connection."
    }
  }

  private var postScanRecordingSource: String? {
    guard !store.busy, !store.tripActive, store.adapters == 1, store.recognizedVehicle != .differentVehicle,
      let read = store.lastControllerRead, read.started_at == store.returnedAdapterForScan,
      let source = store.data?.recordingSource(afterDiscovery: store.returnedDiscovery), store.tripSources.contains(source) else { return nil }
    return source
  }

  private var canScan: Bool {
    !store.busy && !store.tripActive && store.recognizedVehicle != .differentVehicle
      && (store.adapters == 1 || store.parkedBridge != nil) && (store.adapters ?? 0) <= 1
  }

  private var overview: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 20) {
        HStack(spacing: 16) {
          Image(systemName: store.tripActive ? "waveform" : "cable.connector")
            .font(.title).foregroundStyle(.cyan).accessibilityHidden(true)
          VStack(alignment: .leading, spacing: 4) {
            Text(store.tripActive ? "Recording your drive" : store.connectionLabel).font(.title2.bold())
            if store.tripActive {
              if let reading = store.liveTrip.lastVehicleReading {
                Text("Last sample with readings at \(reading.formatted(date: .omitted, time: .standard))")
                  .foregroundStyle(.secondary)
              } else { Text("Waiting for the car to answer").foregroundStyle(.secondary) }
            } else if store.adapters == 0 {
              Text("Plug DiCE into your XC70 and connect its USB cable to this Mac.")
                .foregroundStyle(.secondary)
            }
          }
          Spacer()
          if store.tripActive {
            Button(store.tripStopping ? "Saving…" : "Stop and save") { store.stopTrip() }
              .buttonStyle(.borderedProminent).disabled(store.tripStopping)
          } else if store.adapters == 1, store.recognizedVehicle != .differentVehicle {
            if store.busy {
              ProgressView().controlSize(.small)
            } else {
              Button("Scan parked car…") { controllerRead = true }.buttonStyle(.borderedProminent)
              Button("Record a drive") {
                if let source = store.data?.recordingSource, store.tripSources.contains(source) {
                  store.startTrip(source, profile: .combined)
                } else { mode = "Trips" }
              }
            }
          }
        }.controlSize(.large)
        if scanStarted { ProgressView("Reading controllers…").controlSize(.small) }
        if !scanFeedback.isEmpty { Text(scanFeedback).textSelection(.enabled) }
        if !store.tripActive, store.liveTrip.state.hasPrefix("Incomplete") || store.liveTrip.state.hasPrefix("Could not start") {
          Label(store.liveTrip.lastVehicleReading == nil ? "Recorder stopped before any readings arrived. See the activity log." : "Recording interrupted. See the activity log.", systemImage: "exclamationmark.circle")
            .foregroundStyle(.orange).textSelection(.enabled)
        }
        Divider()
        HStack(alignment: .top, spacing: 24) {
          OwnerVehicleMap(
            data: store.data, settingsPath: try? store.resourcePath("case-path"),
            showController: { selected = $0; mode = "Vehicle plan" },
            showComponent: { code in
              partFilter = ""
              componentSystem = ""
              tracedOnly = false
              partID = code
              mode = "Components"
            },
            showLamp: { code in lampFilter = ""; lampCode = code; mode = "Lighting" },
            showElectrical: openElectrical, revision: mapRevision
          ).frame(maxWidth: .infinity, alignment: .leading)
          Divider()
          VStack(alignment: .leading, spacing: 12) {
            Text("Last drive").font(.title3.bold())
            if let trip = store.data?.lastDrive {
              if let date = trip.recordingDate {
                Text(date.formatted(date: .abbreviated, time: .shortened)).foregroundStyle(.secondary)
              }
              if trip.summary.covered_s > 0 {
                let distance = metric ? trip.summary.distance_km : trip.summary.distance_km / 1.609344
                Text("\(distance.formatted(.number.precision(.fractionLength(1)))) \(metric ? "km" : "mi") recorded")
                  .font(.headline)
              }
              if trip.summary.recording_incomplete {
                Text("Partial recording").foregroundStyle(.secondary)
              }
              Button(driveReport == nil ? "View recording" : "Read drive findings") { openLastDrive() }
            } else { Text("No saved drives yet.").foregroundStyle(.secondary) }
            Divider()
            Text("Last parked scan").font(.title3.bold())
            if let attempt = store.data?.last_parked_session, attempt.isNewer(than: store.lastControllerRead) {
              Text(caseTimestamp(attempt.time)?.formatted() ?? attempt.time).foregroundStyle(.secondary)
              Text("Engine emissions check").font(.callout)
              Button("View emissions results") { emissionsSummary = true }
            } else if let read = store.lastControllerRead {
              Text(read.started_at.formatted(date: .abbreviated, time: .shortened)).foregroundStyle(.secondary)
              let count = Set(read.operations.filter { $0.status == "replied" }.map(\.module)).count
              Text(count == 1 ? "1 controller answered" : "\(count) controllers answered")
              Button("View scan results") { reloadShopHistory(); scanResults = true }.disabled(store.data == nil)
            } else { Text("No parked scan saved yet.").foregroundStyle(.secondary) }
          }.frame(width: 240, alignment: .leading)
        }
        Divider()
        HStack {
          Button("Ask about my car…") { agent = true }
          Button("Electrical checks") { openElectrical("") }
          if let signalReport { Button("Unresolved readings") { signalPreview = signalReport } }
          Button("Repair history") { repairs = true }
          Spacer()
          if driveReport != nil || (store.data?.trips.count ?? 0) > 1 {
            Button("All drives") { selectedDrive = nil; driveHistory = true }
          }
        }
        DisclosureGroup("Activity log", isExpanded: $activityExpanded) { activity.frame(height: 155) }
      }.padding(24).frame(maxWidth: 1450, alignment: .leading)
    }
  }

  private func openElectrical(_ search: String) {
    electricalSearch = search
    electricalChecks = true
  }

  private func openLastDrive() {
    if let url = driveReport, (PDFDocument(url: url)?.pageCount ?? 0) > 0 {
      sheet = SheetPage(url: url, number: 1)
    } else {
      driveReport = nil
      selectedDrive = store.data?.lastDrive
      driveHistory = true
    }
  }

  private func reloadShopHistory() {
    do {
      shopReports = try ReportArchive(settings: store.resourcePath("case-path")).shopReports()
      shopReportError = nil
    } catch {
      shopReports = []
      shopReportError = error.localizedDescription
    }
  }

  @ViewBuilder private var selectedShopHistory: some View {
    if let shopReportError {
      Text("Could not read the shop scan history: " + shopReportError)
        .font(.callout).foregroundStyle(.orange)
    } else if !shopReports.isEmpty {
      if shopReports.allSatisfy({ $0.result(for: selected) == nil }) {
        Text("Not listed in the archived shop scans.").font(.callout).foregroundStyle(.secondary)
      } else {
        ForEach(Array(shopReports.enumerated()), id: \.offset) { _, report in
          if let row = report.result(for: selected) {
            VStack(alignment: .leading, spacing: 3) {
              Text("Shop scan · " + report.date).font(.callout.bold())
              Text(report.source).font(.caption).foregroundStyle(.secondary)
              ShopModuleResult(row: row).font(.callout)
            }
          }
        }.id(selected)
      }
    }
  }

  private var inspector: some View {
    VStack(alignment: .leading, spacing: 12) {
      Text("CONTROLLER").font(.caption.bold()).foregroundStyle(.secondary)
      Text(selected).font(.system(size: 35, weight: .bold, design: .monospaced)).foregroundStyle(
        .cyan)
      if let item = store.data?.modules.first(where: { $0.code == selected }) {
        Text(item.name).font(.headline)
        Text(item.system).foregroundStyle(.secondary)
        if circuits.values.contains(where: { $0.module == selected }) {
          Button("Show traced circuits") {
            partFilter = selected
            componentSystem = ""
            tracedOnly = true
            mode = "Components"
          }
        }
        if let pin = pins.first(where: { $0.id == selected }) {
          Text(pin.region).font(.callout)
          if let url = store.data?.wiring?.source.factoryManual {
            Button {
              sheet = SheetPage(url: url, number: pin.page)
            } label: {
              Label("Factory location · p. \(pin.page)", systemImage: "doc.text.magnifyingglass")
            }
          }
        }
        Divider()
        if let read = store.lastControllerRead, read.operations.contains(where: { $0.module == selected }) {
          ParkedReadRows(read: read, module: selected)
          Divider()
        }
        let evidence = store.data?.captures.filter { $0.module == selected } ?? []
        Text("Archived controller evidence").font(.headline)
        Text(
          evidence.isEmpty
            ? "No named diagnostic capture." : evidence.map(\.summary).joined(separator: "\n")
        )
        .font(.callout).foregroundStyle(.secondary)
        selectedShopHistory
        details("Documented inputs", item.reads)
        details("Factory functions", item.controls)
        details("App reads", item.capability.app_reads)
        ForEach(
          [
            ("Owner preferences", item.capability.owner_preferences),
            ("Maintenance", item.capability.maintenance),
            ("Experiments", item.capability.experiments),
          ], id: \.0
        ) { title, candidates in
          if !candidates.isEmpty {
            DisclosureGroup(title) {
              ForEach(candidates, id: \.self) { row in
                VStack(alignment: .leading) {
                  Text(row.title).bold()
                  Text(row.detail)
                }.font(.callout)
              }
            }
          }
        }
        Text(item.qualification).font(.caption).foregroundStyle(.secondary)
      } else {
        Text("Case catalog unavailable.").foregroundStyle(.secondary)
      }
    }.textSelection(.enabled)
  }
  @ViewBuilder private func details(_ title: String, _ rows: [String]) -> some View {
    if !rows.isEmpty {
      DisclosureGroup(title) {
        VStack(alignment: .leading, spacing: 6) {
          ForEach(rows, id: \.self) { Text($0).font(.callout) }
        }.frame(maxWidth: .infinity, alignment: .leading)
      }
    }
  }
  private var activity: some View {
    VStack(alignment: .leading, spacing: 7) {
      HStack {
        Label("Activity", systemImage: "terminal").font(.headline)
        TextField("Filter activity", text: $logFilter).textFieldStyle(.roundedBorder).frame(
          maxWidth: 140)
        Spacer()
        Button("Add symptom…") {
          symptom = ""
          symptomEntry = true
        }.disabled(store.busy)
        Button(playback == nil ? "Replay archive" : "Stop replay") {
          if let playback {
            playback.cancel()
            self.playback = nil
            return
          }
          let archive = store.data?.archive ?? []
          replay.removeAll()
          if reducedMotion {
            replay = archive
            return
          }
          playback = Task { @MainActor in
            for line in archive {
              if Task.isCancelled { return }
              replay.append(line)
              do { try await Task.sleep(for: .milliseconds(200)) } catch { return }
            }
            playback = nil
          }
        }.disabled(store.data?.archive.isEmpty != false)
      }
      ScrollView {
        VStack(alignment: .leading, spacing: 3) {
          if let last = store.data?.last_parked_session,
            logFilter.isEmpty
              || [last.time, last.status, last.summary].joined(separator: " ")
                .localizedCaseInsensitiveContains(logFilter)
          {
            DisclosureGroup("Last parked attempt · " + last.time + " · " + last.status) {
              Text(last.summary).textSelection(.enabled).frame(
                maxWidth: .infinity, alignment: .leading)
            }
          }
          ForEach(Array((store.data?.case_observations ?? []).enumerated()), id: \.offset) {
            _, observation in
            if logFilter.isEmpty || observation.localizedCaseInsensitiveContains(logFilter) {
              Text("Reported · Vehicle · " + observation)
            }
          }
          if store.events.isEmpty && replay.isEmpty {
            ForEach(store.data?.archivedFaults ?? [], id: \.self) { fault in
              if logFilter.isEmpty || fault.localizedCaseInsensitiveContains(logFilter) {
                Label("Archived · " + fault, systemImage: "clock").foregroundStyle(.orange)
              }
            }
            Text("\(store.data?.archive.count ?? 0) archived entries available for replay.")
              .foregroundStyle(.secondary)
          }
          ForEach(
            Array((store.events + replay.map { "ARCHIVE  " + $0 }).enumerated()), id: \.offset
          ) { _, line in
            if logFilter.isEmpty || line.localizedCaseInsensitiveContains(logFilter) { Text(line) }
          }
        }.frame(maxWidth: .infinity, alignment: .leading).font(
          .system(.caption, design: .monospaced)
        ).textSelection(.enabled)
      }
    }.padding(12).background(Color.black.opacity(0.3))
  }
  private var agentTarget: String {
    if mode == "Overview" || mode == "Trips" { return "OVERVIEW" }
    if mode == "Components" { return activePart.map { "COMPONENT:" + $0.id } ?? "OVERVIEW" }
    return selected
  }
  private var agentTitle: String {
    if mode == "Components", let part = activePart {
      return [part.id, part.description].filter { !$0.isEmpty }.joined(separator: " · ")
    }
    return agentTarget == "OVERVIEW" ? "your XC70" : agentTarget
  }
  private var agentPanel: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Ask about \(agentTitle)").font(.title2.bold())
        Spacer()
        Button("Done") { agent = false }
      }
      Picker("Agent", selection: $provider) {
        Text("Codex").tag("codex")
        Text("Claude").tag("claude")
      }.pickerStyle(.segmented)
      Text(
        "Sending shares your question, selected case context and optional owner repair brief with the external provider and uses your signed-in plan."
      ).font(.caption)
        .foregroundStyle(.secondary)
      TextEditor(text: $question).frame(height: 85).border(.secondary.opacity(0.3))
      Button(provider == "codex" ? "Send to Codex" : "Send to Claude") {
        store.run(provider, [agentTarget], question: question)
      }
      .disabled(store.busy || question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
      if store.busy { ProgressView().controlSize(.small) }
      if !store.agentReply.isEmpty { Text(store.replyContext).font(.caption.bold()) }
      ScrollView {
        Text(store.agentReply).textSelection(.enabled).frame(
          maxWidth: .infinity, alignment: .leading)
      }
    }.padding().frame(minWidth: 500, minHeight: 410)
  }
}
