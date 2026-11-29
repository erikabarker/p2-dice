import SwiftUI

struct LampList: View {
  let rows: [CaseData.Lamp]
  let selected: String?
  @Binding var filter: String
  let select: (String) -> Void

  var body: some View {
    VStack(alignment: .leading) {
      Text("Exterior lighting").font(.title2.bold())
      TextField("Find a lamp or location", text: $filter).textFieldStyle(.roundedBorder)
      if rows.isEmpty {
        Text(filter.isEmpty ? "No lamp inventory in this case." : "No matching lamps.")
          .foregroundStyle(.secondary)
        Spacer()
      } else {
        List(rows) { lamp in
          Button {
            select(lamp.code)
          } label: {
            HStack {
              VStack(alignment: .leading) {
                Text(lamp.name).font(.headline)
                Text(lamp.region).font(.caption).foregroundStyle(.secondary)
              }
              Spacer()
              if selected == lamp.code { Image(systemName: "checkmark").foregroundStyle(.cyan) }
            }.contentShape(Rectangle())
          }.buttonStyle(.plain)
        }
      }
    }.padding()
  }
}

struct LampInspector: View {
  let lamp: CaseData.Lamp
  let manual: URL?
  let busy: Bool
  let record: (String) -> Void
  let open: (SheetPage) -> Void

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      Text(lamp.region).font(.caption.bold()).foregroundStyle(.cyan)
      Text(lamp.name).font(.title2.bold())
      Text(lamp.code).font(.system(.caption, design: .monospaced)).foregroundStyle(.secondary)
      Divider()
      Text("Case evidence").font(.headline)
      Text(lamp.status.replacingOccurrences(of: "_", with: " "))
      if lamp.evidence.isEmpty {
        Text("No recorded observation for this lamp.").foregroundStyle(.secondary)
      } else {
        ForEach(Array(lamp.evidence.enumerated()), id: \.offset) { _, record in Text(record) }
      }
      Menu("Record visual observation") {
        Button("Seen on") { record("lit") }
        Button("Seen out") { record("out") }
        Button("Intermittent") { record("intermittent") }
      }.disabled(busy).help("Save what you observed on this lamp to the private case.")
      Divider()
      Text("Bulb monitoring").font(.headline)
      Text(lamp.monitoring)
      if !lamp.sensors.isEmpty {
        Text(lamp.sensors.joined(separator: " · ")).foregroundStyle(.secondary)
      }
      if !lamp.monitor_source.isEmpty {
        DisclosureGroup("Monitoring source") {
          Text(lamp.monitor_source).font(.caption).foregroundStyle(.secondary)
        }
      }
      Text("Service check").font(.headline)
      Text(lamp.service_check)
      if let manual, let page = lamp.page, (1...265).contains(page) {
        Button {
          open(SheetPage(url: manual, number: page))
        } label: {
          Label("Wiring drawing · p. \(page)", systemImage: "doc.text.magnifyingglass")
        }
      }
    }.textSelection(.enabled)
  }
}
