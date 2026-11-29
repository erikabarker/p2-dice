import SwiftUI

private typealias ReportState<Value> = SwiftUI.State<Value>

struct ScanReports: View {
  var settings: () throws -> String
  @Environment(\.dismiss) private var dismiss
  @ReportState private var reports: [URL] = []
  @ReportState private var message = ""
  @ReportState private var sheet: SheetPage?

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Scan reports").font(.title2.bold())
        Spacer()
        Button("Done") { dismiss() }
      }
      Text("Print the vendor scan to PDF, then import the original for this vehicle.")
      Button("Import PDF…") {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.pdf]
        if panel.runModal() == .OK, let source = panel.url {
          do {
            let archive = try ReportArchive(settings: settings())
            let saved = try archive.save(source)
            reports = try archive.reports()
            sheet = SheetPage(url: saved, number: 1)
            message = ""
          } catch { message = error.localizedDescription }
        }
      }
      if !message.isEmpty { Text(message).foregroundStyle(.orange) }
      if reports.isEmpty { Text("No scan PDFs archived.").foregroundStyle(.secondary) }
      ScrollView {
        VStack(alignment: .leading) {
          ForEach(reports, id: \.self) { report in
            Button(
              "Imported \(report.importDate.formatted()) · \(String(report.deletingPathExtension().lastPathComponent.suffix(8)))"
            ) {
              sheet = SheetPage(url: report, number: 1)
            }
          }
        }.frame(maxWidth: .infinity, alignment: .leading)
      }
    }.padding(18).frame(width: 470, height: 320)
      .onAppear {
        do { reports = try ReportArchive(settings: settings()).reports() } catch {
          message = error.localizedDescription
        }
      }.sheet(item: $sheet) { item in
        VStack {
          FactoryPage(sheet: item)
          Button("Close report") { sheet = nil }.padding(6)
        }
        .frame(minWidth: 650, minHeight: 460)
      }
  }
}
