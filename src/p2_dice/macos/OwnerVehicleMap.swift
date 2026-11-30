import QuickLook
import SwiftUI

private typealias MapState<T> = SwiftUI.State<T>

private enum MapFocus: Identifiable {
  case inspection(MapFinding), lamp(CaseData.Lamp), controller(PlanPin, String)

  var id: String {
    switch self {
    case .inspection(let item): "inspection/" + item.id
    case .lamp(let lamp): "lamp/" + lamp.code
    case .controller(let pin, _): "controller/" + pin.id
    }
  }

  var title: String {
    switch self {
    case .inspection(let item): item.title
    case .lamp(let lamp): lamp.name
    case .controller(_, let name): name
    }
  }

  var location: String {
    switch self {
    case .inspection(let item): item.location
    case .lamp(let lamp): lamp.region
    case .controller(let pin, _): pin.region
    }
  }

  var bounds: CGRect? {
    switch self {
    case .inspection(let item): return FindingRegion(rawValue: item.region)?.bounds
    case .controller(let pin, _):
      return CGRect(x: pin.x - 0.025, y: pin.y - 0.055, width: 0.05, height: 0.11)
    case .lamp(let lamp):
      let center: (CGFloat, CGFloat)
      switch lamp.region.lowercased() {
      case "front left": center = (0.06, 0.77)
      case "front right": center = (0.06, 0.23)
      case "rear left": center = (0.94, 0.81)
      case "rear right": center = (0.94, 0.19)
      case "left fender": center = (0.18, 0.85)
      case "right fender": center = (0.18, 0.15)
      case "left mirror": center = (0.33, 0.92)
      case "right mirror": center = (0.33, 0.08)
      case "tailgate":
        if lamp.code != "STOP_CENTER" {
          return CGRect(x: 0.90, y: 0.30, width: 0.08, height: 0.40)
        }
        center = (0.93, 0.5)
      default: return nil
      }
      return CGRect(x: center.0 - 0.025, y: center.1 - 0.055, width: 0.05, height: 0.11)
    }
  }

  var isRegion: Bool {
    if case .inspection = self { return true }
    return false
  }
}

struct OwnerVehicleMap: View {
  let data: CaseData?
  let settingsPath: String?
  let showController: (String) -> Void
  let showComponent: (String) -> Void
  let showLamp: (String) -> Void
  var showElectrical: ((String) -> Void)? = nil
  var revision = 0

  @MapState private var inspections: [MapFinding] = []
  @MapState private var selectedID: String?
  @MapState private var detail: MapFocus?
  @MapState private var loadError: String?
  @MapState private var preview: URL?

  private var directory: URL? {
    settingsPath.map { URL(fileURLWithPath: $0).deletingLastPathComponent() }
  }
  private var observations: [MapFocus] {
    inspections.map(MapFocus.inspection) + (data?.lighting ?? []).compactMap {
      ["Seen out", "Seen intermittent"].contains($0.status) ? .lamp($0) : nil
    }
  }
  private var controllers: [MapFocus] {
    pins.map { pin in
      .controller(pin, data?.modules.first(where: { $0.code == pin.id })?.name ?? pin.region)
    }
  }
  private var selection: MapFocus? {
    (observations + controllers).first { $0.id == selectedID } ?? observations.first
  }

  private var otherMarkers: [MapFocus] {
    let pool: [MapFocus]
    if case .controller = selection { pool = controllers }
    else { pool = observations.isEmpty ? controllers : observations }
    return pool.filter { $0.id != selection?.id && $0.bounds != selection?.bounds }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      HStack {
        Text("On the car").font(.headline)
        Spacer()
        Menu {
          if !observations.isEmpty {
            Section("Saved observations") { choices(observations) }
          }
          Section("Controller locations") { choices(controllers) }
        } label: { Label("Choose an area", systemImage: "scope") }.fixedSize()
      }
      if let url = Bundle.main.url(forResource: "xc70-plan", withExtension: "webp"),
        let image = NSImage(contentsOf: url) {
        Image(nsImage: image).resizable().scaledToFit()
          .accessibilityHidden(true)
          .overlay {
            GeometryReader { g in
              let w = g.size.width, h = g.size.height
              if let focus = selection, let rect = focus.bounds {
                let tint: Color = focus.isRegion ? .orange : .accentColor
                Button { detail = focus } label: {
                  RoundedRectangle(cornerRadius: 12).fill(tint.opacity(0.25))
                    .overlay { RoundedRectangle(cornerRadius: 12).strokeBorder(tint,
                      style: StrokeStyle(lineWidth: 2, dash: focus.isRegion ? [5, 3] : [])) }
                    .overlay { Image(systemName: focus.isRegion ? "scope" : "location.fill")
                      .font(.callout.bold()).foregroundStyle(.white).shadow(radius: 2) }
                    .frame(width: max(24, w * rect.width), height: max(24, h * rect.height))
                    .contentShape(Rectangle())
                }.buttonStyle(.plain).position(x: w * rect.midX, y: h * rect.midY)
                  .accessibilityLabel("Inspect " + focus.location)
              }
              ForEach(otherMarkers) { option in
                if let rect = option.bounds {
                  Button {
                    selectedID = option.id
                    detail = option
                  } label: {
                    Image(systemName: "circle.fill").font(.system(size: 8))
                      .foregroundStyle(option.isRegion ? Color.orange : Color.accentColor)
                      .frame(width: 26, height: 26).contentShape(Circle())
                  }.buttonStyle(.plain).position(x: w * rect.midX, y: h * rect.midY)
                    .accessibilityLabel(option.title).help(option.title)
                }
              }
            }
          }
          .frame(maxWidth: 520).frame(maxWidth: .infinity)
      }
      if let focus = selection {
        Button { detail = focus } label: {
          HStack {
            VStack(alignment: .leading, spacing: 3) {
              Text(focus.title).font(.callout.weight(.semibold))
              Text(focus.location).font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            Image(systemName: "chevron.right").foregroundStyle(.secondary)
          }.contentShape(Rectangle())
        }.buttonStyle(.plain).accessibilityHint("Opens the location and its evidence")
      }
      if let loadError { Text(loadError).font(.caption).foregroundStyle(.secondary) }
    }.task(id: settingsPath) { reload() }
    .onChange(of: revision) { _, _ in reload() }
    .sheet(item: $detail) { focus in
      VStack(alignment: .leading, spacing: 14) {
        HStack {
          Text(focus.title).font(.title2.bold())
          Spacer()
          Button("Done") { detail = nil }.keyboardShortcut(.cancelAction)
        }
        Text(focus.location).foregroundStyle(.secondary)
        Divider()
        ScrollView {
          VStack(alignment: .leading, spacing: 12) { information(focus) }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
      }.padding(22).frame(width: 480, height: 420)
        .quickLookPreview($preview)
    }
  }

  private func reload() {
    do {
      inspections = try directory.map(MapFinding.load(in:)) ?? []
      loadError = nil
    } catch {
      inspections = []
      loadError = "Saved map findings could not be opened. " + error.localizedDescription
    }
    if case .inspection(let openFinding) = detail, !inspections.contains(openFinding) {
      preview = nil
      detail = nil
    }
  }

  private func choices(_ options: [MapFocus]) -> some View {
    ForEach(options) { option in
      Button { selectedID = option.id } label: {
        if selection?.id == option.id { Label(option.title, systemImage: "checkmark") }
        else { Text(option.title) }
      }
    }
  }

  @ViewBuilder private func information(_ focus: MapFocus) -> some View {
    switch focus {
    case .inspection(let item):
      Text(item.evidenceLabel + " · " + item.observedOn).font(.headline)
      Text(item.observation)
      if !item.hypotheses.isEmpty {
        Text("Possible causes").font(.headline)
        ForEach(Array(item.hypotheses.enumerated()), id: \.offset) { _, hypothesis in
          VStack(alignment: .leading, spacing: 2) {
            Text(hypothesis.likelihood == "leading" ? "Leading explanation · " + hypothesis.title : hypothesis.title)
              .fontWeight(.medium)
            Text(hypothesis.basis).foregroundStyle(.secondary)
          }
        }
      }
      if !item.nextCheck.isEmpty { Text("What to check next").font(.headline); Text(item.nextCheck) }
      if let directory, !item.sources.isEmpty {
        Text("Evidence").font(.headline)
        ForEach(Array(item.sources.enumerated()), id: \.offset) { _, source in
          let file = source.previewURL(in: directory)
          Button { preview = file } label: { Label(source.title, systemImage: "doc.text.magnifyingglass") }
            .disabled(file == nil)
        }
      }
      if let term = item.electricalSearch, !term.isEmpty, let showElectrical {
        Button("Trace electrical circuit") { detail = nil; showElectrical(term) }
      }
      if let part = item.component, data?.wiring?.components?.contains(where: { $0.id == part }) == true {
        Button("View component") { detail = nil; showComponent(part) }
      }
    case .lamp(let lamp):
      Text("Visual check").font(.headline)
      Text(lamp.evidence.first ?? lamp.status)
      Text(lamp.service_check)
      Button("Open lamp record") { detail = nil; showLamp(lamp.code) }
    case .controller(let pin, _):
      Text("Factory location · wiring manual p. \(pin.page)").font(.headline)
      if let capture = data?.captures.first(where: { $0.module == pin.id }) {
        Text("Saved controller record").font(.headline)
        Text(capture.summary)
      }
      Button("Open controller") { detail = nil; showController(pin.id) }
    }
  }
}
