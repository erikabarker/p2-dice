import AppKit
import PDFKit
import SwiftUI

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
  @ViewState private var mode = "Vehicle plan"
  @AppStorage("TripMetricUnits") private var metric = false
  @ViewState private var shoppingCode: String?
  private var shoppingPart: CaseData.Part? {
    store.data?.parts?.first { $0.code == shoppingCode } ?? store.data?.parts?.first
  }
  @ViewState private var partID: String?
  @ViewState private var partFilter = ""
  @ViewState private var componentSystem = ""
  private var componentSystems: [String] {
    Set(store.data?.component_cases?.values.flatMap(\.systems) ?? []).sorted()
  }
  private var parts: [CaseData.Wiring.Component] {
    (store.data?.wiring?.components ?? []).filter {
      $0.matches(partFilter, dossier: store.data?.component_cases?[$0.id])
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
  @ViewState private var scanResults = false
  @ViewState private var symptomEntry = false
  @ViewState private var symptom = ""
  @ViewState private var playback: Task<Void, Never>?
  @Environment(\.accessibilityReduceMotion) private var reducedMotion

  private var viewPicker: some View {
    Picker("View", selection: $mode) {
      ForEach(["Vehicle plan", "Catalog", "Trips", "Lighting", "Components", "Parts"], id: \.self) {
        Text($0)
      }
    }.labelsHidden()
  }

  var body: some View {
    VStack(spacing: 0) {
      HStack(spacing: 12) {
        Image(systemName: "car.side").font(.title2).foregroundStyle(.cyan)
        VStack(alignment: .leading) {
          Text("XC70").font(.title2.bold())
          Text("2004  /  Electrical workbench").font(.caption).foregroundStyle(.secondary)
        }
        Spacer()
        ViewThatFits(in: .horizontal) {
          viewPicker.pickerStyle(.segmented).fixedSize()
          viewPicker.pickerStyle(.menu).fixedSize()
        }
        Button("Repairs") { repairs = true }
          .sheet(isPresented: $repairs) {
            RepairsView(settings: { try store.resourcePath("case-path") })
          }
        Button {
          agent = true
        } label: {
          Label("Ask agent", systemImage: "bubble.left.and.bubble.right")
        }
      }.padding()
      Divider()
      if let error = store.loadError {
        Text("Case data unavailable · \(error)").foregroundStyle(.orange).textSelection(.enabled)
          .padding(7)
      }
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
            ComponentList(
              parts: parts, selected: activePart?.id, systems: componentSystems,
              system: $componentSystem, query: $partFilter
            ) {
              partID = $0
            }
          } else if mode == "Lighting" {
            DashPhotoPanel(warnings: store.data?.lamp_warnings ?? [], busy: store.busy) { warning in
              store.run("native-lamp-warning", [warning.rawValue])
            }
            LampList(rows: lamps, selected: activeLamp?.code, filter: $lampFilter) { lampCode = $0 }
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
          activity.frame(height: 175)
        }.frame(minWidth: 435)
        ScrollView {
          Group {
            if mode == "Parts" {
              if let part = shoppingPart {
                OfferInspector(part: part, busy: store.busy) {
                  store.run("native-prices", [part.code])
                }
              }
            } else if mode == "Trips" {
              TripTrend(samples: store.liveTrip.recent, metric: metric)
            } else if mode == "Components" {
              if let part = activePart, let wiring = store.data?.wiring {
                ComponentInspector(
                  part: part, wiring: wiring, dossier: store.data?.component_cases?[part.id],
                  busy: store.busy,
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
        }
        .frame(minWidth: 240, idealWidth: 295, maxWidth: 390)
      }
      Divider()
      HStack {
        VStack(alignment: .leading) {
          Text(store.connectionLabel).font(.callout.bold())
          Text(
            store.tripActive
              ? "Trip recording · stop after parking" : "Parked · key II · engine off · Mac awake"
          ).font(.caption).foregroundStyle(
            .secondary)
        }
        Spacer()
        Toggle(
          "Read emissions on connection",
          isOn: Binding(get: { store.armed }, set: { store.setArmed($0) })
        )
        .disabled(store.busy)
        Button("Read emissions now") { store.beginSession() }.disabled(
          store.busy || store.adapters != 1)
      }.padding(.horizontal, 10).padding(.top, 6)
      HStack {
        Button("Refresh archive") { store.run("native-refresh") }
        Button("Scan reports…") { reports = true }
          .sheet(isPresented: $reports) { ScanReports(settings: { try store.resourcePath("case-path") }) }
        Button("Import trace…") {
          let picker = NSOpenPanel()
          picker.title = "Choose a trace recorded from this case vehicle"
          if picker.runModal() == .OK, let url = picker.url {
            store.run("native-import", [url.path])
          }
        }
        Spacer()
        if store.busy { ProgressView().controlSize(.small) }
        if store.parkedBridge != nil {
          Button(store.supportsParkedBaseline ? "Read parked baseline…" : "Read CEM ID & ECM faults…") {
            controllerRead = true
          }
          .alert(store.supportsParkedBaseline ? "Read a parked baseline?" : "Read CEM identity and engine faults?", isPresented: $controllerRead) {
            Button("Cancel", role: .cancel) {}
            Button("Read once") { store.run("parked-controller-read") }
            Button("Collect previous results") { store.run("parked-collect") }
          } message: {
            if store.supportsParkedBaseline {
              Text("Park with the key at II and the engine off. Windows requests the supported Volvo controller identifications and engine faults, then returns DiCE to the Mac to read emissions codes, readiness, available freeze-frame data and supported signals.")
            } else {
              Text("Park the car, turn the key to II and leave the engine off. The prepared Windows DiCE reads the central electronics ID and Volvo engine fault codes.")
            }
          }
        }
        Button("Parked signal check…") { probe = true }
      }.disabled(store.busy).padding(10)
    }
    .background(Color(red: 0.105, green: 0.125, blue: 0.155))
    .preferredColorScheme(.dark).frame(minWidth: 750, minHeight: 510)
    .task {
      store.reload()
      store.startMonitor()
    }
    .onReceive(store.$data) { data in
      if data != nil { reloadShopHistory() }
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
          Text("Factory manual · PDF page \(item.number)")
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
                          lastControllerRead: store.lastControllerRead)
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
    if mode == "Components" { return activePart.map { "COMPONENT:" + $0.id } ?? "OVERVIEW" }
    return selected
  }
  private var agentTitle: String {
    if mode == "Components", let part = activePart {
      return [part.id, part.description].filter { !$0.isEmpty }.joined(separator: " · ")
    }
    return agentTarget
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
