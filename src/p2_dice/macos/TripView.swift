import SwiftUI

struct TripView: View {
  let data: CaseData?

  var body: some View {
    ScrollView {
      VStack(alignment: .leading, spacing: 12) {
        Text("Trip efficiency").font(.title2.bold())
        if let data {
          if data.trips.isEmpty && data.fills.isEmpty {
            Label(
              "No trip recordings or completed fuel-fill intervals in this case.",
              systemImage: "road.lanes"
            )
            .foregroundStyle(.secondary)
          }
          ForEach(Array(data.trips.enumerated()), id: \.offset) { _, trip in
            let summary = trip.summary
            GroupBox {
              VStack(alignment: .leading, spacing: 5) {
                Text(trip.name).font(.headline)
                Text(
                  summary.us_mpg.map {
                    $0.formatted(.number.precision(.fractionLength(1))) + " US MPG"
                  } ?? "Trip MPG unavailable"
                )
                .font(.title3.bold()).foregroundStyle(.cyan)
                Text("Observed distance  \(summary.distance_km.formatted()) km")
                Text(
                  "Speed coverage  \(summary.covered_s.formatted()) s   ·   Fuel coverage  \(summary.fuel_covered_s.formatted()) s"
                )
                if summary.skipped_s > 0 {
                  Text("Excluded gaps  \(summary.skipped_s.formatted()) s")
                }
                if summary.recording_incomplete {
                  Text("Recording interrupted").foregroundStyle(.orange)
                }
              }.frame(maxWidth: .infinity, alignment: .leading)
            }
          }
          if !data.fills.isEmpty {
            Text("Full-to-full intervals").font(.headline)
            ForEach(Array(data.fills.enumerated()), id: \.offset) { _, fill in
              Text(
                "\(fill.start_mi.formatted())–\(fill.end_mi.formatted()) mi  ·  \(fill.us_gallons.formatted()) US gal  ·  \(fill.us_mpg.formatted(.number.precision(.fractionLength(1)))) US MPG"
              )
            }
          }
        }
      }.frame(maxWidth: .infinity, alignment: .leading).padding().textSelection(.enabled)
    }
  }
}
