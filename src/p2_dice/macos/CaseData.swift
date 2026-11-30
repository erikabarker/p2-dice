import AppKit
import Foundation
import SwiftUI

struct Candidate: Decodable, Hashable {
  let title: String
  let detail: String
  let source: String
}

struct Module: Decodable, Identifiable {
  var id: String { code }
  let code, name, system, qualification: String
  let reads, controls: [String]
  let capability: Capability

  struct Capability: Decodable {
    let app_reads: [String]
    let owner_preferences, maintenance, experiments: [Candidate]
  }
}

struct ParkedControllerRead: Decodable {
  struct Operation: Decodable {
    let module, status, summary: String
    var operation: String? = nil
  }
  let started_at: Date
  let operations: [Operation]
  let replies: [CaseData.Capture]

  static func load(from directory: URL) throws -> Self? {
    let url = directory.appendingPathComponent("last-controller-read.json")
    do {
      let decoder = JSONDecoder()
      decoder.dateDecodingStrategy = .iso8601
      return try decoder.decode(Self.self, from: Data(contentsOf: url))
    } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
      return nil
    }
  }
}

struct SensorEvidence: Decodable {
  let time, status, source_file: String
  let error: String?
  let readings: [Reading]

  struct Reading: Decodable, Identifiable {
    let source, pid, label, unit, status: String
    let raw: [String]?
    let time: String?
    let value: Double?
    var id: String { source + pid }
  }
}

struct CaseData: Decodable {
  struct LampWarning: Decodable { let category, label, imported_at: String }
  let lamp_warnings: [LampWarning]?
  struct ParkedSession: Decodable { let time, summary, status: String }
  let last_parked_session: ParkedSession?
  let case_observations: [String]?
  let component_cases: [String: ComponentCase]?
  struct ComponentCase: Decodable {
    let part_number: String?
    let condition: String
    let systems, controllers, observations, readings, functions, operations, checks: [String]
  }
  let lighting: [Lamp]?
  struct Lamp: Decodable, Identifiable {
    var id: String { code }
    let code, name, region, monitoring, monitor_source, service_check, status: String
    let page: Int?
    let sensors, evidence: [String]
  }
  let parts: [Part]?
  struct Part: Decodable, Identifiable {
    var id: String { code }
    let code, name, fitment, search: String
    let applies_to: [String]
    let offers: [Offer]
    struct Offer: Decodable {
      let retailer, product, url, checked: String
      let pack: Int
      let usd: Double
    }
    var pricedOffers: [Offer] {
      offers.filter { $0.pack > 0 && $0.usd > 0 }.sorted { $0.usd < $1.usd }
    }
  }
  let sensor_evidence: [SensorEvidence]?
  let trips: [Trip]
  let fills: [Fill]
  struct Trip: Decodable {
    let name: String
    let summary: Summary
    struct Summary: Decodable {
      let started_at: String?
      let us_mpg: Double?
      let distance_km, covered_s, fuel_covered_s, skipped_s: Double
      let recording_incomplete: Bool
      let speed_bands: [SpeedBand]?
      struct SpeedBand: Decodable {
        let lower_mph: Int
        let seconds, distance_km, load_seconds: Double
        let mean_load_pct, us_gal_per_100_mi: Double?
      }
    }
  }
  struct Fill: Decodable {
    let start_mi, end_mi, us_gallons, us_mpg: Double
  }
  let modules: [Module]
  let wiring: Wiring?
  let captures: [Capture]
  let sessions: [Session]
  let discoveries: [Discovery]
  let scan_batches: [Batch]

  struct Wiring: Decodable {
    struct Component: Decodable, Identifiable {
      var id: String { designation }
      struct Description: Decodable { let text: String }
      let designation, description: String
      let descriptions: [Description]?
      let pages: [Int]
      func matches(_ query: String, dossier: ComponentCase? = nil) -> Bool {
        let query = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if query.isEmpty { return true }
        let names =
          ([designation, description] + (descriptions ?? []).map(\.text)
          + (dossier?.systems ?? []) + (dossier?.controllers ?? [])).map { $0.lowercased() }
        if names.contains(where: { $0.contains(query) }) { return true }
        if query.contains("/") { return false }
        let terms = query.split(whereSeparator: { !$0.isLetter && !$0.isNumber })
          .map(String.init).filter { !Self.qualifiers.contains($0) }
        return !terms.isEmpty
          && terms.allSatisfy { term in
            let equivalents = Self.vocabulary[term] ?? [term]
            return equivalents.contains { word in
              names.contains { name in
                (" "
                  + name.split(whereSeparator: { !$0.isLetter && !$0.isNumber }).joined(
                    separator: " ") + " ").contains(" " + word + " ")
              }
            }
          }
      }
      private static let qualifiers: Set<String> = [
        "the", "my", "a", "an", "is", "it", "works", "working", "intermittent", "intermittently",
        "cuts", "out", "sometimes", "stopped", "stops", "does", "not", "work",
      ]
      private static let vocabulary = [
        "awd": ["awd", "all wheel drive", "differential"],
        "blower": ["blower", "passenger compartment fan"],
        "cabin": ["cabin", "passenger compartment"],
        "hvac": ["hvac", "climate"],
        "headlight": ["headlight", "headlamp"],
        "hood": ["hood", "bonnet"],
      ]
    }
    struct Page: Decodable, Identifiable {
      var id: Int { page }
      let page: Int
      let kind, title: String
      var scope: String {
        guard kind == "schematic" else { return "Shared index · check individual callouts" }
        if title.contains("V70/XC70") { return "V70/XC70 sheet" }
        if title.contains("XC90") || title.contains("V70") || title.contains("XC70") {
          return "See model in sheet title"
        }
        return "Model and options on drawing"
      }
    }
    let components: [Component]?
    let page_catalog: [Page]?

    struct Source: Decodable {
      let local_url: URL?
      let sha256: String?
      var factoryManual: URL? {
        guard sha256 == "71f682c85282e8e802e6f16638134b90b791503978912261d61daf853ecf8b12",
          let local_url, local_url.isFileURL
        else { return nil }
        return local_url
      }
    }
    let source: Source
  }
  struct Capture: Decodable, Hashable {
    let module, status: String
    let response_can_id, trace_sha256, `protocol`, evidence: String?
    let identification: Identification?
    let dtcs: [String]?
    struct Identification: Decodable, Hashable { let hardware_part_number: String }
    var summary: String {
      ([
        status.replacingOccurrences(of: "_", with: " "), response_can_id,
        identification.map { "Part " + $0.hardware_part_number },
      ]
      .compactMap { $0 } + (dtcs ?? [])).joined(separator: " · ")
    }
  }
  struct Session: Decodable {
    struct Section: Decodable {
      struct Response: Decodable {
        let source_address, status: String?
        let dtcs: [String]?
      }
      let responses: [Response]?
    }
    struct Body: Decodable { let stored, pending, readiness: Section }
    let name: String
    let data: Body
  }
  struct Discovery: Decodable {
    struct Body: Decodable {
      struct Source: Decodable {
        let source_address: String
        let signals: [String: String]
      }
      let status: String
      let error, cleanup_error, usb_close_error: String?
      let sources: [Source]
      struct OxygenPositionRead: Decodable {
        let source_address, status: String
        let positions: [String]
      }
      let oxygen_positions: [OxygenPositionRead]?
      let oxygen_positions_error: String?
    }
    let name: String
    let data: Body
  }
  struct Batch: Decodable {
    struct Body: Decodable {
      struct Transaction: Decodable {
        let operation: String?
        let status: String
        let request_record: Int?
        let reply_records: [Int]?
        let error: String?
        let result: Capture?
      }
      let trace_sha256: String?
      let record_count: Int?
      let transactions: [Transaction]
    }
    let name: String
    let source_uri: String?
    let data: Body
  }
  var archivedFaults: [String] {
    var seen = Set<String>()
    for session in sessions {
      for (label, section) in [("stored", session.data.stored), ("pending", session.data.pending)] {
        for row in section.responses ?? [] where row.status == "replied" {
          for code in row.dtcs ?? [] {
            seen.insert("\(code) · \(label) · responder \(row.source_address ?? "unknown")")
          }
        }
      }
    }
    return seen.sorted()
  }
  var archive: [String] {
    var lines: [String] = []
    for session in sessions {
      for (label, section) in [
        ("Stored", session.data.stored), ("Pending", session.data.pending),
        ("Readiness", session.data.readiness),
      ] {
        for row in section.responses ?? [] {
          let codes = row.dtcs?.joined(separator: " ") ?? ""
          lines.append(
            "\(session.name)  ·  \(label)  \(row.source_address ?? "Unknown source")  \(row.status ?? "unknown") \(codes)"
          )
        }
      }
    }
    for discovery in discoveries {
      let report = discovery.data
      var header = "\(discovery.name) · Discovery \(report.status)"
      if report.sources.isEmpty { header += " · No responding sources recorded" }
      for (stage, error) in [
        ("Read", report.error), ("Cleanup", report.cleanup_error),
        ("USB close", report.usb_close_error),
      ] {
        if let error { header += " · \(stage): \(error)" }
      }
      lines.append(header)
      for row in report.sources {
        let signals = row.signals.sorted { $0.key < $1.key }.map {
          "\($0.key): \($0.value.replacingOccurrences(of: "_", with: " "))"
        }
        lines.append("\(row.source_address) · \(signals.joined(separator: ", "))")
      }
      if let error = report.oxygen_positions_error {
        lines.append("Oxygen-sensor positions unavailable · \(error)")
      }
      for reading in report.oxygen_positions ?? [] {
        let result = reading.status == "replied"
          ? (reading.positions.isEmpty ? "No positions reported" : reading.positions.joined(separator: " · "))
          : reading.status.replacingOccurrences(of: "_", with: " ")
        lines.append("\(reading.source_address) · Reported oxygen-sensor positions · \(result)")
      }
    }
    for batch in scan_batches {
      for tx in batch.data.transactions {
        lines.append("\(batch.name)  ·  \(tx.operation ?? "Unrecognized request")  ·  \(tx.status)")
      }
    }
    for capture in captures {
      lines.append("\(capture.module)  ·  \(capture.status)  \(capture.response_can_id ?? "")")
    }
    return lines
  }
}

@MainActor
final class CaseStore: ObservableObject {
  @Published var data: CaseData?
  @Published var lastControllerRead: ParkedControllerRead?
  private(set) var returnedScan: Date?
  @Published private(set) var returnedAdapterForScan: Date?
  private(set) var returnedDiscovery: String?
  private let adapterCount: () -> Int?

  init(adapterCount: @escaping () -> Int? = diceCount) { self.adapterCount = adapterCount }

  @Published var events: [String] = []
  @Published var busy = false
  @Published var agentReply = ""
  @Published var replyContext = ""
  @Published var loadError: String?
  @Published var adapters: Int?
  @Published var sessionStatus = ""
  @Published var armed = UserDefaults.standard.bool(forKey: "NextDiCEReadArmed")
  private var monitor: Task<Void, Never>?
  private var edge = AdapterEdge()
  private var attachment = VehicleAttachment()
  private var connectionGeneration = 0
  private var readAfterRecognition = false
  @Published var recognizedVehicle: VehicleRecognition?

  func startMonitor() {
    guard monitor == nil else { return }
    monitor = Task {
      while !Task.isCancelled {
        let count = adapterCount()
        if count != adapters {
          adapters = count
          if count != 1 { returnedAdapterForScan = nil }
          connectionGeneration += 1
          recognizedVehicle = nil
          sessionStatus = ""
        }
        let emissionsArmed = edge.update(count: count, armed: armed, busy: busy)
        if attachment.update(count: count, busy: busy) {
          readAfterRecognition = emissionsArmed
          sessionStatus = "Checking vehicle…"
          run("recognize-vehicle")
        }
        do { try await Task.sleep(for: .seconds(2)) } catch { return }
      }
    }
  }

  func setArmed(_ enabled: Bool) {
    UserDefaults.standard.set(enabled, forKey: "NextDiCEReadArmed")
    armed = enabled
  }

  func beginSession() {
    guard !busy, adapterCount() == 1 else { return }
    setArmed(false)
    sessionStatus = "Reading emissions data…"
    run("native-session")
  }

  var connectionLabel: String {
    switch adapters {
    case nil: return "USB presence unavailable"
    case 0: return "DiCE disconnected"
    case 1:
      if !sessionStatus.isEmpty { return sessionStatus }
      return recognizedVehicle?.label ?? "DiCE attached · ECU unverified"
    default: return "Multiple DiCE adapters · select one by disconnecting the others"
    }
  }
  @Published var liveTrip = TripLive()
  @Published var tripActive = false
  @Published var tripStopping = false
  private var tripInput: FileHandle?

  var tripSources: [String] {
    guard let data else { return [] }
    var sources = Set(data.discoveries.flatMap {
      $0.data.sources.filter { $0.signals.values.contains("advertised") }.map(\.source_address)
    })
    for report in data.sensor_evidence ?? [] {
      for reading in report.readings where reading.status == "replied" && reading.value != nil {
        sources.insert(reading.source)
      }
    }
    for entry in data.sessions {
      for section in [entry.data.stored, entry.data.pending, entry.data.readiness] {
        for response in section.responses ?? [] where response.status == "replied" {
          if let address = response.source_address { sources.insert(address) }
        }
      }
    }
    return sources.sorted()
  }

  func startTrip(_ source: String, profile: TripProfile = .road) {
    guard !busy, !tripActive, tripSources.contains(source), adapterCount() == 1 else { return }
    do {
      let process = Process()
      let input = Pipe()
      let output = Pipe()
      process.executableURL = URL(fileURLWithPath: try resourcePath("python-path"))
      process.arguments = [
        "-m", "p2_dice.case_trip", try resourcePath("case-path"), "--source", source,
      ] + profile.arguments
      process.standardInput = input
      process.standardOutput = output
      process.standardError = output
      try process.run()
      let activity = ProcessInfo.processInfo.beginActivity(
        options: .idleSystemSleepDisabled, reason: "Recording the current DiCE trip")
      busy = true
      tripActive = true
      tripStopping = false
      tripInput = input.fileHandleForWriting
      liveTrip = TripLive(source: source, state: "Starting", profile: profile)
      events.append("Trip recorder started · " + source)
      Task {
        var failure: String?
        do {
          for try await line in output.fileHandleForReading.bytes.lines {
            if let row = try? JSONDecoder().decode(TripSample.self, from: Data(line.utf8)) {
              liveTrip.receive(row)
              if row.status == "error" || row.status == "interrupted" {
                failure = row.message ?? row.status
              }
              liveTrip.state =
                tripStopping
                ? "Stopping" : row.status == "support" ? "Checking signals" : row.status
            } else if !line.isEmpty {
              events.append(String(line.prefix(1000)))
            }
          }
        } catch {
          failure = error.localizedDescription
          try? output.fileHandleForReading.close()
          stopTrip()
        }
        await Task.detached { process.waitUntilExit() }.value
        ProcessInfo.processInfo.endActivity(activity)
        try? tripInput?.close()
        tripInput = nil
        if process.terminationStatus != 0 || failure != nil {
          liveTrip.state =
            "Incomplete · " + (failure ?? "exit \(process.terminationStatus); see Activity")
        } else {
          liveTrip.state = "Recorder finished"
        }
        events.append(liveTrip.state)
        tripActive = false
        tripStopping = false
        busy = false
        run("native-refresh")
      }
    } catch {
      liveTrip = TripLive(source: source, state: "Could not start · " + error.localizedDescription,
        profile: profile)
      events.append(liveTrip.state)
    }
  }
  func stopTrip() {
    guard tripActive, !tripStopping else { return }
    tripStopping = true
    liveTrip.state = "Stopping"
    // EOF is the recorder’s graceful-stop signal, including when this process exits.
    try? tripInput?.close()
    tripInput = nil
  }

  func resourcePath(_ name: String) throws -> String {
    guard let url = Bundle.main.url(forResource: name, withExtension: "txt") else {
      throw CocoaError(
        .fileNoSuchFile, userInfo: [NSLocalizedDescriptionKey: "Missing \(name).txt"])
    }
    return try String(contentsOf: url, encoding: .utf8).trimmingCharacters(
      in: .whitespacesAndNewlines)
  }
  func reload() {
    do {
      let directory = URL(fileURLWithPath: try resourcePath("case-path")).deletingLastPathComponent()
      data = try JSONDecoder().decode(
        CaseData.self, from: Data(contentsOf: directory.appendingPathComponent("dashboard-data.json")))
      lastControllerRead = try ParkedControllerRead.load(from: directory)
      loadError = nil
    } catch {
      lastControllerRead = nil
      loadError = error.localizedDescription
    }
  }

  var parkedBridge: URL? {
    Bundle.main.url(forResource: "parked_bridge", withExtension: "py", subdirectory: "parked-bridge")
  }

  var supportsParkedBaseline: Bool {
    Bundle.main.url(forResource: "parked-baseline-v1", withExtension: nil, subdirectory: "parked-bridge") != nil
  }

  var parkedReadLabel: String { supportsParkedBaseline ? "Parked baseline" : "CEM ID & ECM faults" }

  struct EmissionsClear: Decodable {
    struct Capture: Decodable { let time, status, summary: String }
    struct Acknowledgement: Decodable { let time, source: String }
    let time, status, summary: String
    let before, after: Capture?
    let ack: Acknowledgement?
    let clear_error: String?
  }

  @Published private(set) var lastEmissionsClear: EmissionsClear?
  @Published private(set) var emissionsClearError: String?
  @Published private(set) var clearingEmissions = false

  var canClearEmissions: Bool { adapters == 1 && !busy }

  func clearEmissions() {
    guard canClearEmissions, adapterCount() == 1 else {
      emissionsClearError = "The clear needs one connected DiCE and an idle workbench."
      return
    }
    run("native-clear-emissions")
  }

  func loadEmissionsClear() {
    guard !clearingEmissions else { return }
    struct Settings: Decodable { let archive: String }
    do {
      let file = URL(fileURLWithPath: try resourcePath("case-path"))
      let decoder = JSONDecoder()
      let settings = try decoder.decode(Settings.self, from: Data(contentsOf: file))
      let archive = URL(fileURLWithPath: settings.archive, relativeTo: file.deletingLastPathComponent())
      let files = try FileManager.default.contentsOfDirectory(
        at: archive, includingPropertiesForKeys: nil)
      if let newest = files.filter({
        $0.lastPathComponent.hasPrefix("emissions-clear-") && $0.pathExtension == "json"
      }).max(by: { $0.lastPathComponent < $1.lastPathComponent }) {
        lastEmissionsClear = try decoder.decode(EmissionsClear.self, from: Data(contentsOf: newest))
      }
    } catch let error as CocoaError where error.code == .fileReadNoSuchFile {
      return
    } catch {
      emissionsClearError = "Could not read the emissions clear archive: " + error.localizedDescription
    }
  }

  private struct BridgeOutcome: Decodable {
    let status, summary: String
    let started_at: Date?
    struct Stage: Decodable {
      let status: String
      let report, started_at, finished_at: String?

      func finished(between requested: Date, and now: Date) -> Bool {
        guard status == "complete", let started_at, let finished_at,
          let start = try? Date(started_at, strategy: .iso8601),
          let finish = try? Date(finished_at, strategy: .iso8601) else { return false }
        return requested <= start && start <= finish && finish <= now
      }
    }
    let baseline_stages: [String: Stage]?
  }

  func run(_ action: String, _ extra: [String] = [], question: String? = nil) {
    guard !busy else { return }
    let clear = action == "native-clear-emissions"
    if clear {
      emissionsClearError = nil
      lastEmissionsClear = nil
    }
    do {
      let python = try resourcePath("python-path")
      let settings = try resourcePath("case-path")
      let arguments: [String]
      let recognition = action == "recognize-vehicle"
      let generation = connectionGeneration
      let collectOnly = action == "parked-collect"
      let controllerRead = action == "parked-controller-read" || collectOnly
      let requested = Date()
      if controllerRead { returnedScan = nil; returnedAdapterForScan = nil; returnedDiscovery = nil }
      let label = collectOnly ? "Collect parked results" : (controllerRead ? parkedReadLabel : action)
      if recognition {
        arguments = ["-B", "-m", "p2_dice.vehicle_presence", settings]
      } else if controllerRead {
        guard let parkedBridge else { throw CocoaError(.fileNoSuchFile) }
        let readFlag = supportsParkedBaseline ? "--parked-baseline" : "--parked-engine-off"
        arguments = ["-B", "-E", "-s", parkedBridge.path, settings, collectOnly ? "--collect-only" : readFlag]
        if supportsParkedBaseline && !collectOnly && armed { setArmed(false) }
      } else {
        arguments = ["-m", question == nil ? "p2_dice.case_app" : "p2_dice.case_agent", settings, action] + extra
      }
      busy = true
      if clear { clearingEmissions = true }
      if !recognition { events.append("Started · \(label)") }
      if question != nil {
        agentReply = ""
        replyContext = ([action.capitalized] + extra).joined(separator: " · ")
      }
      Task {
        do {
          let result = try await Task.detached {
            let process = Process()
            let pipe = Pipe()
            let input = Pipe()
            process.executableURL = URL(fileURLWithPath: python)
            process.arguments = arguments
            process.standardOutput = pipe
            process.standardError = pipe
            process.standardInput = input
            try process.run()
            if let question {
              try input.fileHandleForWriting.write(contentsOf: Data(question.utf8))
            }
            try input.fileHandleForWriting.close()
            let bytes = pipe.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()
            return (process.terminationStatus, String(decoding: bytes, as: UTF8.self))
          }.value
          if recognition {
            busy = false
            let continueEmissions = readAfterRecognition
            readAfterRecognition = false
            guard generation == connectionGeneration, adapters == 1 else { return }
            let observed = VehicleRecognition(rawValue: result.1.trimmingCharacters(in: .whitespacesAndNewlines)) ?? .unavailable
            recognizedVehicle = observed
            sessionStatus = ""
            if continueEmissions && armed && observed != .differentVehicle { beginSession() }
            return
          }
          if action == "native-session" {
            if result.0 == 0 && generation == connectionGeneration && adapters == 1
              && recognizedVehicle != .matched && recognizedVehicle != .differentVehicle {
              recognizedVehicle = .unidentified
            }
            sessionStatus =
              result.0 == 0
              ? (recognizedVehicle == nil ? "Session finished · see archived ECU results" : "")
              : "Session incomplete · see Activity; retry with Read emissions now"
          }
          let status = result.0 == 0 ? "Completed" : "Failed (\(result.0))"
          let bridgeDecoder = JSONDecoder()
          bridgeDecoder.dateDecodingStrategy = .iso8601
          if question != nil { agentReply = result.1 }
          if clear {
            if let report = try? JSONDecoder().decode(EmissionsClear.self, from: Data(result.1.utf8)) {
              lastEmissionsClear = report
              events.append("Emissions clear · \(report.status)\n\(report.summary)")
            } else {
              emissionsClearError = "Clear result unavailable · " + result.1
              events.append(emissionsClearError ?? status)
            }
          } else if controllerRead, let report = try? bridgeDecoder.decode(BridgeOutcome.self, from: Data(result.1.utf8)) {
            if ["complete", "partial"].contains(report.status) {
              returnedScan = report.started_at
              let discovery = report.baseline_stages?["supported_signals"]
              if report.baseline_stages?["usb_handoff"]?.finished(between: requested, and: Date()) == true,
                adapterCount() == 1, discovery?.status != "unverified" {
                if let discovery, ["complete", "partial"].contains(discovery.status) { returnedDiscovery = discovery.report }
                returnedAdapterForScan = report.started_at
              }
            }
            events.append("\(label) · \(report.status)\n\(report.summary)")
          } else {
            events.append(
              "\(status) · \(label)" + (question == nil && !result.1.isEmpty ? "\n\(result.1)" : ""))
          }
          if question == nil && !clear { reload() }
        } catch {
          if recognition {
            if generation == connectionGeneration { recognizedVehicle = .unavailable }
            readAfterRecognition = false
            busy = false
            return
          }
          if action == "native-session" { sessionStatus = "Read failed · retry with Read emissions now" }
          events.append("\(action) · \(error.localizedDescription)")
          if question != nil { agentReply = error.localizedDescription }
          if clear { emissionsClearError = error.localizedDescription }
        }
        busy = false
        if clear {
          clearingEmissions = false
          if lastEmissionsClear?.before != nil { run("native-refresh") }
        }
      }
    } catch {
      if action == "recognize-vehicle" {
        readAfterRecognition = false
        recognizedVehicle = .unavailable
        sessionStatus = ""
        return
      }
      if clear { emissionsClearError = error.localizedDescription }
      if action == "native-session" { sessionStatus = "Read failed · retry with Read emissions now" }
      events.append(error.localizedDescription)
    }
  }
}
