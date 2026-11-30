import SwiftUI

struct ElectricalChecks: View {
  @ObservedObject var store: CaseStore
  @Environment(\.dismiss) private var dismiss
  private typealias Field<Value> = SwiftUI.State<Value>
  @Field private var query: String
  @Field private var history: [ElectricalHistory] = []
  @Field private var selectedID: String?
  @Field private var archiveError: String?
  @Field private var sheet: SheetPage?
  @Field private var testTarget: String?
  @Field private var note = ""
  @Field private var saving: ElectricalTestDraft?
  @Field private var priorAttempt: ElectricalTestDraft?
  @Field private var saveError: String?
  @Field private var saveNotice: String?

  init(store: CaseStore, initialSearch: String = "") {
    self.store = store
    _query = Field(initialValue: initialSearch)
  }

  private var fuses: [XC70Fuse] { XC70Fuse.catalog.filter { $0.matches(query) } }
  private var codes: [ElectricalHistory] {
    history.filter {
      electricalMatches(query, in: [$0.code, $0.wording, $0.module, $0.date, $0.source])
    }
  }
  private var selected: String? {
    let candidates = codes.map(\.id) + fuses.map(\.id)
    if let selectedID, candidates.contains(selectedID) { return selectedID }
    return candidates.first
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Electrical checks").font(.title2.bold())
        Spacer()
        Button("Done") { dismiss() }.keyboardShortcut(.cancelAction)
      }
      TextField("Find a circuit, fuse number, sensor or fault code", text: $query)
        .textFieldStyle(.roundedBorder)
      if let saveNotice { Text(saveNotice).foregroundStyle(.secondary) }
      if let archiveError { Text(archiveError).foregroundStyle(.orange) }
      HSplitView {
        List(selection: Binding(get: { selected }, set: { selectedID = $0 })) {
          if !codes.isEmpty {
            Section("Shop reports") {
              ForEach(codes) { row in
                VStack(alignment: .leading) {
                  Text(row.wording)
                  Text(row.code).font(.caption)
                }
                .tag(row.id)
              }
            }
          }
          ForEach(XC70Fuse.Panel.allCases, id: \.self) { panel in
            let matches = fuses.filter { $0.panel == panel }
            if !matches.isEmpty {
              Section(panel.rawValue) {
                ForEach(matches) { fuse in
                  VStack(alignment: .leading) {
                    Text(fuse.circuit)
                    Text("\(fuse.id) · \(fuse.amps.formatted()) A").font(.caption)
                  }.tag(fuse.id)
                }
              }
            }
          }
        }.frame(minWidth: 225, idealWidth: 275)
        ScrollView {
          VStack(alignment: .leading, spacing: 12) {
            if let code = codes.first(where: { $0.id == selected }) {
              Text(code.wording).font(.title2.bold())
              Text("\(code.module) · \(code.code)").font(.body.monospaced())
              LabeledContent("Report date", value: code.date)
              LabeledContent("Source", value: code.source)
              Text(
                "This report records what the shop read. The time the fault first occurred and its current status are unknown."
              )
              .font(.callout)
              if code.code == "UEM-0080" {
                Text(
                  "Volvo shows the windshield rain sensor communicating with the upper electronic module. Start by checking whether automatic wiping and the manual wiper settings behave differently."
                )
                Button("Check the rain-sensor circuit") {
                  query = "rain sensor"
                  selectedID = "11C/28"
                }
              }
            } else if let fuse = fuses.first(where: { $0.id == selected }) {
              Text(fuse.circuit).font(.title2.bold())
              Text("\(fuse.id) · \(fuse.amps.formatted()) A").font(.title3.monospacedDigit())
              LabeledContent("Panel", value: fuse.panel.rawValue)
              Text(
                "Model reference · US 2004 XC70 owner’s manual, p. \(fuse.panel.manualPage). Check the fitted panel label for this car."
              )
              .font(.caption).foregroundStyle(.secondary)
              if let manual = URL(
                string:
                  "https://manuals.plus/m/8a580807e8463c0bbbc247debd9d31bb5bb44d26c3d461df0335e4e44ea38142.pdf"
              ) {
                Link("Volvo owner’s manual", destination: manual)
              }
              factory("Fuse panel and rating", page: fuse.drawing)
              if fuse.id == "11B/10" || fuse.id == "11D/12" {
                Text(
                  "Volvo’s wiring drawing separates the rear washer pump (11B/10, 10 A) from the rear wiper motor (11D/12, 15 A)."
                )
                factory("Rear wiper and washer circuit", page: 80)
              }
              if fuse.id == "11D/1" {
                Text(
                  "The owner’s manual groups cargo lighting here. The factory fuse table shows the tailgate cargo lamp on this feed specifically for XC90. The XC70 cargo lamp is on the upper electronic module’s 11C/28 circuit."
                )
              }
              testHistory(fuse.id)
              if fuse.rainFeed {
                Text(
                  "The upper electronic module also supplies the cargo lamp (10/25) and both vanity mirrors (10/114 and 10/115)."
                )
                factory("Cargo and vanity lighting · V70/XC70", page: 69)
                Divider()
                Text("Rain-sensor connection").font(.headline)
                Text(
                  "The green signal wire runs from rain sensor 7/149 pin 1, through connector 54/16 pin 1, to upper electronic module 4/70 pin 13. Passenger fuse 28 feeds the module. The windshield wiper motor has a separate 25 A feed, 11B/13."
                )
                factory("Rain sensor · V70/XC70 circuit", page: 82)
                testHistory("54/16")
              }
            } else {
              ContentUnavailableView(
                "No matching circuit or shop code", systemImage: "magnifyingglass")
            }
          }.frame(maxWidth: .infinity, alignment: .leading).padding()
        }.frame(minWidth: 330)
      }
    }.padding(18).frame(minWidth: 710, minHeight: 505)
      .task {
        do {
          history = ElectricalHistory.rows(
            try ReportArchive(settings: store.resourcePath("case-path")).shopReports())
        } catch { archiveError = "Shop reports could not be loaded: " + error.localizedDescription }
      }
      .sheet(item: $sheet) { item in
        VStack {
          FactoryPage(sheet: item)
          Button("Done") { sheet = nil }.keyboardShortcut(.cancelAction)
        }
        .padding().frame(minWidth: 680, minHeight: 540)
      }
      .sheet(isPresented: Binding(get: { testTarget != nil }, set: { if !$0 { testTarget = nil } }))
    {
      VStack(alignment: .leading, spacing: 12) {
        Text("Record test · " + (testTarget ?? "")).font(.headline)
        TextField("What did you test? Include the result and units.", text: $note, axis: .vertical)
          .lineLimit(2...5).textFieldStyle(.roundedBorder).disabled(saving != nil)
        if let saveError { Text(saveError).foregroundStyle(.orange) }
        HStack {
          Button("Cancel") { testTarget = nil }.keyboardShortcut(.cancelAction).disabled(
            saving != nil)
          Button("Save to car history") {
            guard let testTarget else { return }
            let text = note.trimmingCharacters(in: .whitespacesAndNewlines)
            do {
              let archive = try ReportArchive(settings: store.resourcePath("case-path"))
              let count = try archive.electricalTestCount(component: testTarget, note: text)
              if let previous = priorAttempt, previous.target == testTarget, previous.note == text,
                count > previous.previousMatches {
                closeSavedTest()
                return
              }
              let draft = ElectricalTestDraft(target: testTarget, note: text, previousMatches: count)
              saving = draft
              priorAttempt = draft
              saveError = nil
              store.run("native-component", [testTarget, "tested", text])
              if !store.busy { finishSave() }
            } catch {
              saveError = "Could not read the test archive. " + error.localizedDescription
            }
          }.disabled(
            store.busy || saving != nil
              || !(1...600).contains(note.trimmingCharacters(in: .whitespacesAndNewlines).count))
        }
      }.padding().frame(width: 410)
        .interactiveDismissDisabled(saving != nil)
        .onReceive(store.$busy) { busy in if !busy { finishSave() } }
    }
  }

  private func finishSave() {
    guard let draft = saving else { return }
    saving = nil
    do {
      let archive = try ReportArchive(settings: store.resourcePath("case-path"))
      if try archive.electricalTestCount(component: draft.target, note: draft.note) > draft.previousMatches {
        closeSavedTest()
      } else {
        saveError = store.events.last ?? "No test result was saved. You can retry."
      }
    } catch {
      saveError = "The test archive could not be checked. " + error.localizedDescription
    }
  }

  private func closeSavedTest() {
    saveNotice = "Test result saved to car history."
    testTarget = nil
    note = ""
    priorAttempt = nil
  }

  @ViewBuilder private func factory(_ label: String, page: Int) -> some View {
    if let url = store.data?.wiring?.source.factoryManual {
      Button(label + " · PDF p. \(page)") { sheet = SheetPage(url: url, number: page) }
    } else if let url = URL(
      string:
        "https://v8volvo.se/mekartips/Volvo/Filer%20S-C-V-X_40-60-70-80-90/Volvo%20v70%20v70r%20xc70%20xc90%202004.pdf#page=\(page)"
    ) {
      Link(label + " · PDF p. \(page)", destination: url)
    }
  }

  @ViewBuilder private func testHistory(_ component: String) -> some View {
    let notes = store.data?.component_cases?[component]?.observations
    VStack(alignment: .leading, spacing: 6) {
      Text("Checks on this car · " + component).font(.headline)
      if let notes {
        if !notes.contains(where: {
          $0.contains(" · Test result · ") || $0.contains(" · Measurement · ")
        }) {
          Text(
            "No physical test result recorded. A missing module reply cannot identify a blown fuse."
          )
          .font(.callout).foregroundStyle(.secondary)
        }
        ForEach(Array(notes.enumerated()), id: \.offset) { _, text in Text(text).font(.callout) }
      } else {
        Text("Case findings unavailable for this designation.").foregroundStyle(.secondary)
      }
      Button("Record a test result…") {
        note = ""
        priorAttempt = nil
        saveError = nil
        saveNotice = nil
        testTarget = component
      }
      .disabled(
        store.busy || notes == nil)
    }
  }
}
