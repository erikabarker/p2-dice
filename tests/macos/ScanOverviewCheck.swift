import Foundation
import PDFKit

@main
struct ScanOverviewCheck {
  @MainActor static func main() throws {
    let data = try JSONDecoder().decode(
      CaseData.self, from: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1])))
    let settings = URL(fileURLWithPath: CommandLine.arguments[1])
    let caseFolder = settings.deletingLastPathComponent()
    let document = PDFDocument()
    document.insert(PDFPage(), at: 0)
    precondition(document.write(to: caseFolder.appendingPathComponent("findings.pdf")))
    precondition(document.write(to: caseFolder.deletingLastPathComponent().appendingPathComponent("outside.pdf")))
    precondition(data.lastDrive?.name == "legacy.csv")
    precondition(data.trips.first?.recordingDate == (try? Date("2001-01-02T12:00:00Z", strategy: .iso8601)))
    precondition(data.trips.first?.reportURL(settings: settings)?.lastPathComponent == "findings.pdf")
    precondition(data.lastDrive?.reportURL(settings: settings) == nil)
    try Data().write(to: caseFolder.appendingPathComponent("findings.pdf"))
    precondition(data.trips.first?.reportURL(settings: settings) == nil)
    precondition(data.recordingSource == "0x12")
    precondition(data.recordingSource(afterDiscovery: "test") == "0x12")
    precondition(data.recordingSource(afterDiscovery: "unavailable.json") == nil)
    var base = try JSONSerialization.jsonObject(with: Data(contentsOf: settings)) as! [String: Any]
    base["discoveries"] = []
    func withSensors(_ sources: [String]) throws -> CaseData {
      let readings = sources.flatMap { source in ["0C", "0D", "10"].map { pid in
        ["source": source, "pid": pid, "label": "Reading", "unit": "", "status": "replied", "value": 1] as [String: Any]
      }}
      base["sensor_evidence"] = [["time": "2000-01-01T00:00:00Z", "source_file": "sample", "status": "ok", "readings": readings]]
      return try JSONDecoder().decode(CaseData.self, from: JSONSerialization.data(withJSONObject: base))
    }
    let store = CaseStore()
    store.data = try withSensors(["0x12"])
    precondition(store.data?.recordingSource == "0x12" && store.tripSources == ["0x12"])
    store.data = try withSensors(["0x12", "0x23"])
    precondition(store.data?.recordingSource == nil && store.tripSources == ["0x12", "0x23"])
    base["discoveries"] = [["name": "current", "data": ["status":"partial", "sources":[
      ["source_address":"0x34", "signals":["speed_kph":"advertised", "rpm":"advertised", "maf_gps":"advertised"]]
    ]]]]
    store.data = try withSensors(["0x12"])
    precondition(store.data?.recordingSource(afterDiscovery: "current") == "0x34")
    let control = ParkedControllerRead(started_at: Date(timeIntervalSince1970: 0), operations: [], replies: [])
    precondition(CaseData.ParkedSession(time: "2001-01-02T12:00:00Z", summary: "", status: "").isNewer(than: control))
    let batch = data.scan_batches[0]
    precondition(batch.name == "mixed.log" && batch.data.trace_sha256 == "first")
    let rows = batch.data.transactions
    precondition(rows[0].read == .cem && rows[0].outcome == "Identified · Hardware part 1234567")
    precondition(rows[0].request_record == 2 && rows[0].reply_records == [3, 5, 6])
    precondition(rows[1].read == .ecm && rows[1].outcome == "No reply recorded")
    precondition(rows[2].outcome == "Ambiguous reply")
    precondition(rows[3].outcome == "Invalid reply" && rows[3].error == "Bad fragment")
    precondition(rows[4].read == nil && rows[4].outcome == "Unsupported request")
    precondition(rows[5].outcome == "Replied · 0 codes reported")
    precondition(rows[6].outcome == "Reply recorded · Result details unavailable")
    precondition(rows[7].outcome == "Replied · ECM-1234")
    precondition(data.scan_batches[1].data.transactions.allSatisfy { $0.read != .ecm })
    precondition(data.namedD2Replies == ["CEM", "ECM"])
    typealias Report = ReportArchive.ShopReport
    let shop = Report(date: "2000-04-01", source: "Overview", modules: [
      .init(module: "CEM", codes: [.init(code: "CEM-0100", description: "Shop finding")]),
      .init(module: "TCM", codes: [])
    ])
    let enginePage = Report(date: "2000-04-01", source: "Engine page", modules: [
      .init(module: "ECM", codes: [.init(code: "ECM-9999", description: "Older finding")])
    ])
    let older = Report(date: "1999-01-01", source: "Earlier visit", modules: [
      .init(module: "TCM", codes: [.init(code: "TCM-5555", description: "Older finding")])
    ])
    let attempt = ParkedControllerRead(started_at: .distantPast, operations: [
      .init(module: "CEM", status: "replied", summary: "CEM replied"),
      .init(module: "ECM", status: "no_reply", summary: "Engine did not reply"),
    ], replies: [rows[0].result!])
    let grid = ModuleEvidence.rows(reports: [shop, enginePage, older], read: attempt,
      archivedReplies: data.validatedD2Replies)
    precondition(grid.map(\.id) == ["CEM", "ECM", "TCM"])
    precondition(grid[0].hardware == "1234567" && grid[0].faults == "Not tested")
    precondition(grid[1].faults == "No reply" && grid[1].history[0].row.codes[0].code == "ECM-9999")
    precondition(grid[2].faults == "Not tested" && grid[2].history.map { $0.row.codes.count } == [0, 1])
    precondition(grid[2].history.map(\.date) == ["2000-04-01", "1999-01-01"])
    let rawTCM = try JSONDecoder().decode(CaseData.Capture.self, from: Data(
      #"{"module":"TCM","status":"identification_reply","protocol":"volvo_d2","evidence":"imported_trace","response_can_id":"0x00800005","identification":null,"dtcs":null}"#.utf8))
    let transmission = ParkedControllerRead(started_at: .distantPast,
      operations: [.init(module: "TCM", status: "replied", summary: "TCM replied")], replies: [rawTCM])
    let tcm = ModuleEvidence.rows(reports: [shop], read: transmission, archivedReplies: []).first!
    precondition(tcm.id == "TCM" && tcm.hardware == "Identification reply · Part number undecoded")
    precondition(tcm.faults == "Not tested" && tcm.history[0].row.codes.isEmpty)
    let faultReply = try JSONDecoder().decode(CaseData.Capture.self, from: Data(
      #"{"module":"TCM","status":"fault_reply_unverified","protocol":"volvo_d2","evidence":"imported_trace","response_can_id":"0x00800005","dtcs":null}"#.utf8))
    let fourthRead = ParkedControllerRead(started_at: .distantPast,
      operations: [.init(module: "TCM", status: "no_reply", summary: "No identity", operation: "tcm_identification"),
        .init(module: "TCM", status: "replied", summary: "Fault list received", operation: "tcm_fault_list")],
      replies: [faultReply])
    let independence = ModuleEvidence.rows(reports: [shop], read: fourthRead, archivedReplies: [rawTCM])
    precondition(independence.map(\.id) == ["TCM", "CEM"])
    precondition(independence[0].hardware == "No reply\nEarlier trace · Identification reply")
    precondition(independence[0].faults == "Fault-list reply · Codes undecoded")
    func check(_ module: String, code: String, date: String = "1999-01-15", read: ParkedControllerRead?) -> ShopCodeStatus {
      ShopCodeStatus.compare(.init(id: "row", date: date, source: "Shop", module: module,
        code: code, wording: "Archived finding"), with: read)
    }
    let date = try Date("2000-04-02T12:00:00Z", strategy: .iso8601)
    let ecmCapture = CaseData.Capture(module: "ECM", status: "dtcs_reported", response_can_id: "0x00800021",
      trace_sha256: "synthetic", protocol: "volvo_d2", evidence: "imported_trace", identification: nil, dtcs: ["ECM-1234", "ECM-A1B2"])
    let later = ParkedControllerRead(started_at: date, operations: [
      .init(module: "ECM", status: "replied", summary: "", operation: "ecm_dtcs"),
      .init(module: "CEM", status: "replied", summary: "", operation: "cem_identification"),
      .init(module: "TCM", status: "no_reply", summary: "", operation: "tcm_fault_list")
    ], replies: [ecmCapture, rows[0].result!])
    precondition(check("ECM", code: "ECM-1234", read: later) == .present)
    precondition(check("ECM", code: "ECM-a1b2", read: later) == .present)
    precondition(check("ECM", code: "ECM-ABCD", read: later) == .absent)
    precondition(check("ECM", code: "ECM-1234", date: "2002-01-01", read: later) == .noNewerRead)
    precondition(check("ECM", code: "ECM-1234", date: "2000-04-02", read: later) == .noNewerRead)
    precondition(check("ECM", code: "ECM-1234", date: "08:00:00.000Z", read: later) == .noNewerRead)
    let nearMidnight = ParkedControllerRead(started_at: try Date("2000-04-03T00:30:00Z", strategy: .iso8601),
      operations: later.operations, replies: later.replies)
    precondition(check("ECM", code: "ECM-1234", date: "2000-04-02", read: nearMidnight) == .noNewerRead)
    precondition(check("ECM", code: "ECM-1234", date: "2000-04-02T20:00:00Z", read: nearMidnight) == .present)
    for invalid in ["2000-04-01T12:00:00Z?", "2000-02-31T00:00:00Z"] {
      precondition(check("ECM", code: "ECM-1234", date: invalid, read: later) == .noNewerRead)
    }
    precondition(check("UEM", code: "UEM-9999", read: later) == .unchecked)
    precondition(check("CCM", code: "CCM-AAAA", read: later) == .unchecked)
    precondition(check("CEM", code: "CEM-1000", read: later) == .identity)
    precondition(check("TCM", code: "TCM-1001", read: later) == .noReply)
    precondition(check("ECM", code: "ECM-1234", read: nil) == .unchecked)
    let missing = ParkedControllerRead(started_at: date, operations: later.operations, replies: [])
    precondition(check("ECM", code: "ECM-1234", read: missing) == .incomplete)
    let archived = ModuleEvidence.rows(reports: [], read: nil, archivedReplies: data.validatedD2Replies + [rawTCM])
    precondition(archived.first { $0.id == "TCM" }?.hardware == "Not tested\nEarlier trace · Identification reply")
    precondition(archived.first { $0.id == "CEM" }?.hardware.contains("Earlier trace · 1234567") == true)
    precondition(archived.first { $0.id == "ECM" }?.faults == "Not tested")
    precondition(data.individualD2Reads.map(\.trace_sha256) == ["individual"])
  }
}
