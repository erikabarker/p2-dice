import SwiftUI

struct FactoryCircuit: Decodable {
  let name, module: String
  let page: Int
  let pins: [String]

  static func load(beside settings: String) throws -> [String: Self] {
    let file = URL(fileURLWithPath: settings).deletingLastPathComponent()
      .appendingPathComponent("component-circuits.json")
    do { return try JSONDecoder().decode([String: Self].self, from: Data(contentsOf: file)) }
    catch let error as CocoaError where error.code == .fileReadNoSuchFile { return [:] }
  }
}

struct ComponentList: View {
  let parts: [CaseData.Wiring.Component]
  let selected: String?
  var circuits: [String: FactoryCircuit] = [:]
  let systems: [String]
  @Binding var system: String
  @Binding var query: String
  let select: (String) -> Void
  var body: some View {
    VStack(alignment: .leading) {
      Text("Factory components").font(.title2.bold())
      TextField("Find a component, system, or designation", text: $query).textFieldStyle(
        .roundedBorder)
      if !systems.isEmpty {
        Picker("System", selection: $system) {
          Text("All systems").tag("")
          ForEach(systems, id: \.self) { Text($0).tag($0) }
        }
      }
      Text("\(parts.count) factory references").font(.caption).foregroundStyle(.secondary)
      List(parts) { part in
        Button {
          select(part.id)
        } label: {
          HStack {
            Text(part.id).font(.system(.body, design: .monospaced)).frame(
              width: 65, alignment: .leading)
            Text(circuits[part.id]?.name ?? (part.description.isEmpty ? "Drawing " + part.id : part.description))
            Spacer()
            if selected == part.id { Image(systemName: "checkmark").foregroundStyle(.cyan) }
          }.contentShape(Rectangle())
        }.buttonStyle(.plain)
      }
    }.padding()
  }
}

struct ComponentInspector: View {
  let part: CaseData.Wiring.Component
  let wiring: CaseData.Wiring
  let dossier: CaseData.ComponentCase?
  var circuit: FactoryCircuit? = nil
  let busy: Bool
  let record: (String, String) -> Void
  let open: (SheetPage) -> Void
  private typealias FieldState<T> = SwiftUI.State<T>
  @FieldState private var entry = false
  @FieldState private var kind = "observed"
  @FieldState private var note = ""
  private var characterLimit: Int { kind == "part-number" ? 80 : 600 }
  private var recordedNumber: String {
    dossier?.part_number?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
  }
  private var trimmedNote: String { note.trimmingCharacters(in: .whitespacesAndNewlines) }
  @ViewBuilder private func section(_ title: String, _ lines: [String]) -> some View {
    if !lines.isEmpty {
      DisclosureGroup(title) {
        VStack(alignment: .leading, spacing: 5) {
          ForEach(Array(lines.enumerated()), id: \.offset) { _, text in Text(text).font(.callout) }
        }.frame(maxWidth: .infinity, alignment: .leading)
      }
    }
  }
  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      Text(part.id).font(.title.bold()).foregroundStyle(.cyan)
      Text(circuit?.name ?? (part.description.isEmpty ? "Drawing " + part.id : part.description)).font(.headline)
      if let circuit {
        Text("Wiring to " + circuit.module).font(.headline)
        ForEach(circuit.pins, id: \.self) { Text($0).font(.callout.monospacedDigit()) }
        if let url = wiring.source.factoryManual {
          Button("Open circuit drawing · p. \(circuit.page)") {
            open(SheetPage(url: url, number: circuit.page))
          }
        }
        Divider()
      }
      Text("MY04 V70, XC70, V70R and XC90 share this manual. Equipment varies.").font(.caption)
        .foregroundStyle(.secondary)
      if let dossier {
        Text("Condition: " + dossier.condition).font(.subheadline.bold())
        if dossier.operations.isEmpty {
          Text("No verified Mac read for this component").font(.callout).foregroundStyle(.secondary)
        } else {
          section("App operations", dossier.operations)
        }
        section("Case observations", dossier.observations)
        section("Owner checks", dossier.checks)
        section("Factory systems", dossier.systems)
        section("Referenced controllers", dossier.controllers)
        section("Documented functions", dossier.functions)
        section("Factory-documented readings", dossier.readings)
      } else {
        Text("No case dossier loaded.").font(.caption).foregroundStyle(.secondary)
      }
      Button("Record finding…") { entry = true }.disabled(busy)
      DisclosureGroup("Factory drawing references") {
        ForEach((wiring.page_catalog ?? []).filter { part.pages.contains($0.page) }) { ref in
          Divider()
          Text(ref.title.isEmpty ? "Factory reference" : ref.title)
          Text(ref.scope).font(.caption).foregroundStyle(.secondary)
          if let url = wiring.source.factoryManual, (1...265).contains(ref.page) {
            Button("Open PDF page \(ref.page)") { open(SheetPage(url: url, number: ref.page)) }
          } else {
            Text("PDF page \(ref.page)").font(.caption)
          }
        }
      }
      if !recordedNumber.isEmpty {
        Text("Recorded part reference").font(.caption.bold())
        Text(recordedNumber).font(.system(.body, design: .monospaced))
        CatalogSearch(description: recordedNumber)
      } else if !part.description.isEmpty {
        DisclosureGroup("Replacement lookup") {
          CatalogSearch(description: part.description)
        }
      }
    }.textSelection(.enabled)
      .sheet(isPresented: $entry) {
        VStack(alignment: .leading, spacing: 12) {
          Text("Record finding · " + part.id).font(.headline)
          Text(part.description)
          Picker("Finding type", selection: $kind) {
            ForEach(["observed", "measured", "tested", "repaired", "part-number"], id: \.self) {
              Text($0 == "part-number" ? "Part number" : $0.capitalized).tag($0)
            }
          }.pickerStyle(.segmented)
          TextField(
            kind == "part-number"
              ? "Part number from label or record" : "Finding, value and units, or work performed",
            text: $note, axis: .vertical
          )
          .textFieldStyle(.roundedBorder).lineLimit(2...5)
          HStack {
            Button("Cancel", role: .cancel) { entry = false }
            Spacer()
            Button("Save to case") {
              record(kind, trimmedNote)
              entry = false
            }
            .disabled(busy || trimmedNote.isEmpty || trimmedNote.count > characterLimit)
          }
          if trimmedNote.count > characterLimit {
            Text("Use \(characterLimit) characters or fewer.").font(.caption)
          }
        }.padding(20).frame(width: 420)
      }
  }
}
