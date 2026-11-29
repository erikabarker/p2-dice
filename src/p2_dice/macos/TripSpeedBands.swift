import SwiftUI

struct TripSpeedBands: View {
  let summary: CaseData.Trip.Summary

  var body: some View {
    if let bands = summary.speed_bands, !bands.isEmpty {
      DisclosureGroup("Highway speed comparison") {
        Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 5) {
          GridRow {
            Text("mph")
            Text("Time")
            Text("US gal/100 mi")
            Text("Engine load")
          }.foregroundStyle(.secondary)
          ForEach(bands, id: \.lower_mph) { band in
            GridRow {
              Text("\(band.lower_mph)–<\(band.lower_mph + 5)")
              Text(Duration.seconds(band.seconds).formatted(.time(pattern: .minuteSecond)))
              Text(band.us_gal_per_100_mi?.formatted(.number.precision(.fractionLength(2))) ?? "—")
              if let load = band.mean_load_pct {
                Text("\(load.formatted(.number.precision(.fractionLength(0))))%")
                  .help("Engine load measured for \(band.load_seconds.formatted()) seconds")
              } else {
                Text("—")
              }
            }
          }
        }.font(.callout.monospacedDigit()).padding(.vertical, 3)
        Text(
          "Counts intervals with both speed readings in the same range. Fuel use requires direct fuel-rate readings throughout those intervals. Compare similar routes and conditions."
        )
        .font(.caption).foregroundStyle(.secondary)
      }
    }
  }
}
