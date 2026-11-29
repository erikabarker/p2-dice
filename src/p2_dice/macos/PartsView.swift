import SwiftUI

struct PartsList: View {
  let rows: [CaseData.Part]
  let selected: String?
  let select: (String) -> Void

  var body: some View {
    VStack(alignment: .leading) {
      Text("Parts shortlist").font(.title2.bold())
      if rows.isEmpty {
        Text("No researched parts in this case.").foregroundStyle(.secondary)
        Spacer()
      } else {
        List(rows) { part in
          Button {
            select(part.code)
          } label: {
            HStack {
              Text(part.name)
              Spacer()
              if selected == part.code { Image(systemName: "checkmark").foregroundStyle(.cyan) }
            }.contentShape(Rectangle())
          }.buttonStyle(.plain)
        }
      }
    }.padding()
  }
}

struct OfferInspector: View {
  let part: CaseData.Part
  let busy: Bool
  let refresh: () -> Void

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      Text(part.name).font(.title2.bold())
      Text(part.fitment).foregroundStyle(.secondary)
      if let lowest = part.pricedOffers.first {
        Text("Lowest recorded package").font(.caption.bold())
        Text(lowest.usd.formatted(.currency(code: "USD"))).font(.title.bold()).foregroundStyle(
          .cyan)
        Text("\(lowest.retailer) · Pack of \(lowest.pack)")
      } else {
        Text("No recorded package price.").foregroundStyle(.secondary)
      }
      Button("Check current prices", action: refresh).disabled(busy)
      ForEach(Array(part.pricedOffers.enumerated()), id: \.offset) { _, offer in
        Divider()
        Text(offer.product).font(.headline)
        Text("\(offer.usd.formatted(.currency(code:"USD"))) · Pack of \(offer.pack)")
        Text("Price checked \(offer.checked)").font(.caption).foregroundStyle(.secondary)
        if let url = URL(string: offer.url), url.scheme == "https", url.host != nil {
          Link("View at " + offer.retailer, destination: url)
        }
      }
      Text("Shipping and tax extra or unknown. Stock unverified.").font(.caption).foregroundStyle(
        .secondary)
    }.textSelection(.enabled)
  }
}

struct CatalogSearch: View {
  let description: String
  var body: some View {
    let query = "2004 Volvo XC70 " + description
    VStack(alignment: .leading, spacing: 4) {
      Text("Retailer catalog search").font(.caption.bold())
      ForEach(["Amazon", "AutoZone"], id: \.self) { retailer in
        let amazon = retailer == "Amazon"
        var link: URLComponents {
          var parts = URLComponents()
          parts.scheme = "https"
          parts.host = amazon ? "www.amazon.com" : "www.autozone.com"
          parts.path = amazon ? "/s" : "/searchresult"
          parts.queryItems = [URLQueryItem(name: amazon ? "k" : "searchText", value: query)]
          return parts
        }
        if let url = link.url { Link(retailer + " search", destination: url) }
      }
    }
  }
}
