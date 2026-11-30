import Charts
import SwiftUI

struct TripTrend: View {
  let samples: [TripSample]
  let metric: Bool
  @AppStorage("TripTrendSignal") private var signal = "Speed"

  private struct Point: Identifiable {
    let id: Double
    let value: Double
    let segment: Int
  }
  private var points: [Point] {
    var points: [Point] = []
    var previous: Double?
    var segment = 0
    for row in samples {
      let (value, signalTime): (Double?, Double?) =
        switch signal {
        case "Load": (row.load_pct, row.load_elapsed_s)
        case "Fuel rate": (row.fuel_rate_lph, row.fuel_elapsed_s)
        default: (row.speed_kph.map { metric ? $0 : $0 / 1.609344 }, row.speed_elapsed_s)
        }
      guard row.measured, let value else {
        previous = nil
        continue
      }
      let elapsed = signalTime ?? row.elapsed_s
      if previous.map({ elapsed - $0 > 5 }) ?? true { segment += 1 }
      points.append(Point(id: elapsed, value: value, segment: segment))
      previous = elapsed
    }
    return points
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 3) {
      HStack {
        Text("Last minute").font(.headline)
        Spacer()
        Picker("Chart signal", selection: $signal) {
          ForEach(["Speed", "Load", "Fuel rate"], id: \.self) { Text($0) }
        }.labelsHidden().fixedSize()
      }
      let readings = points
      if let end = samples.last?.elapsed_s, !readings.isEmpty {
        Chart(readings) { point in
          LineMark(
            x: .value("Time", point.id - end), y: .value(signal, point.value),
            series: .value("Segment", point.segment)
          ).foregroundStyle(.cyan)
          PointMark(x: .value("Time", point.id - end), y: .value(signal, point.value))
            .foregroundStyle(.cyan).symbolSize(8)
        }.chartXScale(domain: -60...0)
          .chartXAxisLabel("Seconds before latest sample")
          .chartYAxisLabel(
            signal == "Speed" ? (metric ? "km/h" : "mph") : signal == "Load" ? "%" : "L/h"
          )
          .frame(height: 110)
      } else {
        Text("No measured \(signal.lowercased()) in this window.")
          .font(.caption).foregroundStyle(.secondary)
      }
    }
  }
}
