import SwiftUI

struct PlanPin: Identifiable {
  let id: String
  let x, y, labelX, labelY: Double
  let page: Int
  let region: String
  let fast: Bool
}

let pins = [
  PlanPin(
    id: "ECM", x: 0.13, y: 0.29, labelX: 0.09, labelY: 0.05, page: 218, region: "Right engine bay",
    fast: true),
  PlanPin(
    id: "TCM", x: 0.15, y: 0.31, labelX: 0.23, labelY: 0.17, page: 217, region: "Right engine bay",
    fast: true),
  PlanPin(
    id: "BCM", x: 0.15, y: 0.67, labelX: 0.09, labelY: 0.91, page: 217,
    region: "Brake hydraulic unit · left engine bay", fast: true),
  PlanPin(
    id: "CEM", x: 0.27, y: 0.66, labelX: 0.27, labelY: 0.79, page: 218,
    region: "Under left dashboard", fast: true),
  PlanPin(
    id: "DIM", x: 0.32, y: 0.65, labelX: 0.37, labelY: 0.95, page: 220,
    region: "Driver instrument cluster", fast: false),
  PlanPin(
    id: "CCM", x: 0.32, y: 0.50, labelX: 0.32, labelY: 0.43, page: 215, region: "Center dashboard",
    fast: false),
  PlanPin(
    id: "DDM", x: 0.44, y: 0.80, labelX: 0.52, labelY: 0.88, page: 215, region: "Left front door",
    fast: false),
  PlanPin(
    id: "PDM", x: 0.44, y: 0.20, labelX: 0.45, labelY: 0.06, page: 215, region: "Right front door",
    fast: false),
  PlanPin(
    id: "PSM", x: 0.46, y: 0.65, labelX: 0.57, labelY: 0.65, page: 218, region: "Under driver seat",
    fast: false),
  PlanPin(
    id: "DEM", x: 0.79, y: 0.50, labelX: 0.80, labelY: 0.33, page: 219, region: "Rear driveline",
    fast: true),
  PlanPin(
    id: "REM", x: 0.89, y: 0.72, labelX: 0.89, labelY: 0.92, page: 218,
    region: "Left rear cargo quarter", fast: false),
]

struct VehiclePlan: View {
  @Binding var selection: String
  let captures: [CaseData.Capture]
  let filter: String
  let cyan = Color.cyan, gold = Color.orange
  var body: some View {
    GeometryReader { proxy in
      let width = min(proxy.size.width - 24, proxy.size.height * 2.0)
      let height = width / 2.0
      ZStack {
        Canvas { ctx, size in
          let step: CGFloat = 24
          var grid = Path()
          for x in stride(from: 0, to: size.width, by: step) {
            grid.move(to: CGPoint(x: x, y: 0))
            grid.addLine(to: CGPoint(x: x, y: size.height))
          }
          for y in stride(from: 0, to: size.height, by: step) {
            grid.move(to: CGPoint(x: 0, y: y))
            grid.addLine(to: CGPoint(x: size.width, y: y))
          }
          ctx.stroke(grid, with: .color(.gray.opacity(0.12)), lineWidth: 0.6)
        }
        ZStack {
          if let url = Bundle.main.url(forResource: "xc70-plan", withExtension: "webp"),
            let image = NSImage(contentsOf: url)
          {
            Image(nsImage: image).resizable().scaledToFit().frame(width: width)
          }
          Canvas { ctx, size in
            func point(_ x: Double, _ y: Double) -> CGPoint {
              CGPoint(x: x * size.width, y: y * size.height)
            }
            for pin in pins
            where pin.id != "CEM" && (filter == "All" || (filter == "High-speed") == pin.fast) {
              var path = Path()
              let bus = pin.fast ? 0.47 : 0.57
              path.move(to: point(0.27, 0.66))
              path.addLine(to: point(0.27, bus))
              path.addLine(to: point(pin.x, bus))
              path.addLine(to: point(pin.x, pin.y))
              ctx.stroke(
                path,
                with: .color((pin.fast ? gold : cyan).opacity(selection == pin.id ? 1 : 0.58)),
                lineWidth: selection == pin.id ? 2.8 : 1.3)
            }
            for pin in pins
            where pin.id == "CEM" || filter == "All" || (filter == "High-speed") == pin.fast {
              let p = point(pin.x, pin.y)
              let color = pin.fast ? gold : cyan
              var leader = Path()
              leader.move(to: p)
              leader.addLine(to: point(pin.labelX, pin.labelY))
              ctx.stroke(leader, with: .color(color.opacity(0.8)), lineWidth: 1)
              ctx.fill(
                Path(ellipseIn: CGRect(x: p.x - 3, y: p.y - 3, width: 6, height: 6)),
                with: .color(color))
            }
          }
          ForEach(
            pins.filter { $0.id == "CEM" || filter == "All" || (filter == "High-speed") == $0.fast }
          ) { pin in
            Button {
              selection = pin.id
            } label: {
              HStack(spacing: 3) {
                Text(pin.id)
                if captures.contains(where: { $0.module == pin.id && !($0.dtcs ?? []).isEmpty }) {
                  Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.pink)
                    .accessibilityLabel("Archived fault code")
                } else if captures.contains(where: { $0.module == pin.id }) {
                  Image(systemName: "doc.text").accessibilityLabel("Named archive record")
                }
              }.font(.system(size: 12, weight: .bold, design: .monospaced))
                .padding(.horizontal, 7).padding(.vertical, 4)
                .background(selection == pin.id ? Color.white : Color(white: 0.1), in: Capsule())
                .foregroundStyle(selection == pin.id ? Color.black : pin.fast ? gold : cyan)
                .overlay(Capsule().strokeBorder(pin.fast ? gold : cyan, lineWidth: 1))
            }.buttonStyle(.plain).position(x: width * pin.labelX, y: height * pin.labelY)
              .accessibilityLabel("\(pin.id), \(pin.region)").help(pin.region)
          }
        }.frame(width: width, height: height)
      }
    }
  }
}
