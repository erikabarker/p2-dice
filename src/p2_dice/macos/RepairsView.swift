import SwiftUI
import UniformTypeIdentifiers

private typealias RepairState<Value> = SwiftUI.State<Value>

struct RepairsView: View {
  var settings: () throws -> String
  @Environment(\.dismiss) private var dismiss
  @RepairState private var records: [RepairRecord] = []
  @RepairState private var selection: String?
  @RepairState private var message = ""
  @RepairState private var photo: NSImage?

  private func reload() throws {
    records = try RepairArchive(settings: settings()).records()
    if !records.contains(where: { $0.id == selection }) { selection = records.first?.id }
  }

  private func update(_ operation: () throws -> Void = {}) {
    do {
      try operation()
      try reload()
      message = ""
    } catch {
      message = error.localizedDescription
      try? reload()
    }
  }

  private func choosePhoto() -> URL? {
    let panel = NSOpenPanel()
    panel.allowedContentTypes = [.image]
    panel.title = "Choose a receipt photo"
    return panel.runModal() == .OK ? panel.url : nil
  }

  @ViewBuilder private func section(_ title: String, rows: [RepairRecord]) -> some View {
    if !rows.isEmpty {
      Section(title) {
        ForEach(rows) { row in Text(row.task.title).tag(row.id) }
      }
    }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        Text("Repairs").font(.title2.bold())
        Spacer()
        Button("Refresh") { update() }
        Button("Close") { dismiss() }
      }.padding(.horizontal)
      if !message.isEmpty { Text(message).foregroundStyle(.orange).padding(.horizontal) }
      if records.isEmpty {
        ContentUnavailableView(
          message.isEmpty ? "No repairs in this case" : "Repair list unavailable",
          systemImage: "wrench.and.screwdriver")
      } else {
        HSplitView {
          List(selection: $selection) {
            ForEach(RepairPriority.allCases, id: \.self) { priority in
              section(
                priority.label,
                rows: records.filter { $0.completedAt == nil && $0.task.priority == priority })
            }
            section("Completed", rows: records.filter { $0.completedAt != nil })
          }.frame(minWidth: 220, idealWidth: 340)
          ScrollView {
            if let record = records.first(where: { $0.id == selection }) {
              VStack(alignment: .leading, spacing: 12) {
                Text(record.task.title).font(.title2.bold())
                if let date = record.completedAt {
                  Label(
                    "Marked done " + date.formatted(date: .abbreviated, time: .shortened),
                    systemImage: "checkmark.circle.fill"
                  ).foregroundStyle(.green)
                } else {
                  Text(record.task.priority.label).font(.headline)
                }
                if let detail = record.task.detail, !detail.isEmpty { Text(detail) }
                if let source = record.task.source, !source.isEmpty {
                  LabeledContent("Source", value: source).font(.callout).foregroundStyle(.secondary)
                }
                Divider()
                if record.completedAt == nil {
                  HStack {
                    Button("Mark done") {
                      update { try RepairArchive(settings: settings()).complete(record.task) }
                    }.buttonStyle(.borderedProminent)
                    Button("Complete with receipt…") {
                      if let photo = choosePhoto() {
                        update {
                          try RepairArchive(settings: settings()).complete(
                            record.task, receipt: photo)
                        }
                      }
                    }
                  }
                } else if let receipt = record.receipt {
                  Button("Open receipt photo") {
                    photo = NSImage(contentsOf: receipt)
                    if photo == nil { message = "The saved receipt photo could not be opened." }
                  }
                } else {
                  Button("Add receipt photo…") {
                    if let photo = choosePhoto() {
                      update {
                        try RepairArchive(settings: settings()).addReceipt(photo, to: record.task)
                      }
                    }
                  }
                }
              }.frame(maxWidth: .infinity, alignment: .leading).padding().textSelection(.enabled)
            }
          }.frame(minWidth: 330)
        }
      }
    }.padding(.top, 12).frame(minWidth: 660, idealWidth: 760, minHeight: 360, idealHeight: 460)
      .onAppear { update() }
      .sheet(isPresented: Binding(get: { photo != nil }, set: { if !$0 { photo = nil } })) {
        VStack {
          if let photo { Image(nsImage: photo).resizable().scaledToFit() }
          Button("Close photo") { photo = nil }
        }.padding().frame(minWidth: 540, minHeight: 440)
      }
  }
}
