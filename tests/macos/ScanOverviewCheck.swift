import Foundation

@main
struct ScanOverviewCheck {
  static func main() throws {
    let data = try JSONDecoder().decode(
      CaseData.self, from: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1])))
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
    precondition(data.individualD2Reads.map(\.trace_sha256) == ["individual"])
  }
}
