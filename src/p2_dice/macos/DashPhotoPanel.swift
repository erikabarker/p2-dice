import SwiftUI
import UniformTypeIdentifiers

private typealias PhotoState<Value> = SwiftUI.State<Value>

struct DashPhotoPanel: View {
  let warnings: [CaseData.LampWarning]
  let busy: Bool
  let save: (DashWarning) -> Void
  @PhotoState private var preview: DashWarning?
  @PhotoState private var reading = false
  @PhotoState private var message = ""

  var body: some View {
    VStack(alignment: .leading, spacing: 5) {
      HStack {
        Text("Dash warnings").font(.headline)
        Spacer()
        Button("Read dash photo…") {
          let picker = NSOpenPanel()
          picker.allowedContentTypes = [.image]
          picker.canChooseDirectories = false
          guard picker.runModal() == .OK, let url = picker.url else { return }
          reading = true
          message = "Reading locally…"
          Task {
            do {
              let result = try await Task.detached { try DashWarning.read(url) }.value
              preview = result
              message =
                result == nil ? "No high-confidence English BULB FAILURE warning found." : ""
            } catch { message = "Could not read the selected image." }
            reading = false
          }
        }.disabled(busy || reading)
      }
      if !message.isEmpty { Text(message).font(.caption).foregroundStyle(.secondary) }
      if !warnings.isEmpty {
        DisclosureGroup("Imported dash warnings (\(warnings.count))") {
          ScrollView {
            ForEach(Array(warnings.enumerated()), id: \.offset) { _, warning in
              Text("\(warning.label) · imported \(warning.imported_at)").frame(
                maxWidth: .infinity, alignment: .leading
              ).textSelection(.enabled)
            }
          }.frame(maxHeight: 95)
        }
      }
    }.padding(.horizontal).padding(.top, 8)
      .sheet(item: $preview) { warning in
        VStack(alignment: .leading, spacing: 14) {
          Text("Import dash warning?").font(.headline)
          Text(warning.text).font(.system(.title3, design: .monospaced))
          Text("Only the warning category and import time are saved to this case.")
          HStack {
            Button("Cancel", role: .cancel) { preview = nil }
            Button("Save warning") {
              preview = nil
              save(warning)
            }.disabled(busy)
          }
        }.padding(24)
      }
  }
}
