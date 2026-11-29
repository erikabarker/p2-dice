import SwiftUI

struct ComponentList: View {
  let parts: [CaseData.Wiring.Component]
  let selected: String?
  @Binding var query: String
  let select: (String) -> Void
  var body: some View {
    VStack(alignment: .leading) {
      Text("Factory components").font(.title2.bold())
      TextField("Find designation or factory description", text: $query).textFieldStyle(
        .roundedBorder)
      Text("\(parts.count) indexed designations").font(.caption).foregroundStyle(.secondary)
      List(parts) { part in
        Button {
          select(part.id)
        } label: {
          HStack {
            Text(part.id).font(.system(.body, design: .monospaced)).frame(
              width: 65, alignment: .leading)
            Text(part.description.isEmpty ? "Unnamed drawing label" : part.description)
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
  let open: (SheetPage) -> Void
  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      Text(part.id).font(.title.bold()).foregroundStyle(.cyan)
      Text(part.description.isEmpty ? "Unnamed drawing label" : part.description).font(.headline)
      Text("MY04 V70, XC70, V70R and XC90 share this manual. Equipment varies.").font(.caption)
        .foregroundStyle(.secondary)
      if !part.description.isEmpty {
        CatalogSearch(description: part.description)
      }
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
    }.textSelection(.enabled)
  }
}
