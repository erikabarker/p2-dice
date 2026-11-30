import SwiftUI

private typealias ScanState<Value> = SwiftUI.State<Value>

enum D2Read: String, CaseIterable {
  case cem = "cem_identification"
  case ecm = "ecm_dtcs"
  case tcm = "tcm_identification"

  case tcmFaults = "tcm_fault_list"

  var title: String {
    switch self {
    case .cem: return "CEM · Hardware identification"
    case .ecm: return "ECM · Trouble codes"
    case .tcm: return "TCM · Identification reply"
    case .tcmFaults: return "TCM · Fault-list reply"
    }
  }

  func reply(_ capture: CaseData.Capture?) -> String {
    validatedReply(capture) ?? "Reply recorded · Result details unavailable"
  }

  func validatedReply(_ capture: CaseData.Capture?) -> String? {
    guard capture?.protocol == "volvo_d2", capture?.evidence == "imported_trace" else { return nil }
    switch self {
    case .cem:
      if capture?.module == "CEM", capture?.status == "identified",
        let number = capture?.identification?.hardware_part_number, !number.isEmpty
      {
        return "Identified · Hardware part \(number)"
      }
    case .tcm:
      if capture?.module == "TCM", capture?.status == "identification_reply",
        capture?.response_can_id?.lowercased() == "0x00800005" {
        return "Identification reply · Part number undecoded"
      }
    case .tcmFaults:
      if capture?.module == "TCM", capture?.status == "fault_reply_unverified",
        capture?.response_can_id?.lowercased() == "0x00800005", capture?.dtcs == nil {
        return "Fault-list reply · Codes undecoded"
      }
    case .ecm:
      if capture?.module == "ECM", capture?.status == "dtcs_reported", let codes = capture?.dtcs {
        return codes.isEmpty
          ? "Replied · 0 codes reported" : "Replied · " + codes.joined(separator: ", ")
      }
    }
    return nil
  }
}

extension ParkedControllerRead.Operation {
  var read: D2Read? {
    if let operation { return D2Read(rawValue: operation) }
    switch module {
    case "CEM": return .cem
    case "ECM": return .ecm
    case "TCM": return .tcm
    default: return nil
    }
  }
}

extension CaseData.Batch.Body.Transaction {
  var read: D2Read? { operation.flatMap(D2Read.init(rawValue:)) }

  var outcome: String {
    switch status {
    case "replied": return read?.reply(result) ?? "Reply for unrecognized operation"
    case "unanswered": return "No reply recorded"
    case "negative_reply": return "Controller declined the read"
    case "reply_pending": return "Controller requested more time · No final reply"
    case "invalid_reply": return "Invalid reply"
    case "ambiguous": return "Ambiguous reply"
    case "unsupported": return "Unsupported request"
    default: return status.replacingOccurrences(of: "_", with: " ")
    }
  }
}

extension CaseData {
  var namedD2Replies: [String] {
    Set(validatedD2Replies.map(\.module)).sorted()
  }

  var validatedD2Replies: [Capture] {
    let individual = individualD2Reads.filter { capture in
      D2Read.allCases.contains { $0.validatedReply(capture) != nil }
    }
    return individual + scan_batches.flatMap { batch in
      batch.data.transactions.compactMap { row in
        guard row.status == "replied", row.read?.validatedReply(row.result) != nil else { return nil }
        return row.result
      }
    }
  }

  var individualD2Reads: [Capture] {
    let inBatches = Set(
      scan_batches.flatMap { batch in
        batch.data.transactions.compactMap { $0.status == "replied" ? $0.result : nil }
      })
    return captures.filter {
      $0.protocol == "volvo_d2" && $0.evidence == "imported_trace"
        && ($0.trace_sha256 == nil || !inBatches.contains($0))
    }
  }
}

struct ModuleEvidence: Identifiable {
  struct ShopResult {
    let date, source: String
    let row: ReportArchive.ShopReport.ModuleResult
  }

  let id: String
  let history: [ShopResult]
  let hardware, faults: String

  static func rows(
    reports: [ReportArchive.ShopReport], read: ParkedControllerRead?, archivedReplies: [CaseData.Capture]
  ) -> [Self] {
    var history: [String: [ShopResult]] = [:]
    for report in reports {
      for row in report.modules {
        history[row.module, default: []].append(ShopResult(date: report.date, source: report.source, row: row))
      }
    }
    var seen = Set<String>()
    let latest = read?.operations.map(\.module).filter { seen.insert($0).inserted } ?? []
    let otherModules = Set(history.keys).union(archivedReplies.map(\.module)).subtracting(latest).sorted()
    return (latest + otherModules).map { module in
      let operations = read?.operations.filter { $0.module == module } ?? []
      var hardware = "Not tested"
      var faults = "Not tested"
      for operation in operations {
        guard let kind = operation.read else { continue }
        let capture = read?.replies.first { $0.module == module && kind.validatedReply($0) != nil }
        let result: String
        switch operation.status {
        case "no_reply": result = "No reply"
        case "not_attempted": result = "Not tested"
        case "replied": result = "Reply details unavailable"
        default: result = operation.summary
        }
        if kind == .cem {
          hardware = result
          if operation.status == "replied", D2Read.cem.validatedReply(capture) != nil,
            let number = capture?.identification?.hardware_part_number {
            hardware = number
          }
        } else if kind == .tcm {
          hardware = operation.status == "replied" ? D2Read.tcm.validatedReply(capture) ?? result : result
        } else if kind == .tcmFaults {
          faults = operation.status == "replied" ? kind.validatedReply(capture) ?? result : result
        } else if kind == .ecm {
          if operation.status == "replied", D2Read.ecm.validatedReply(capture) != nil,
            let codes = capture?.dtcs {
            faults = codes.isEmpty ? "0 codes" : codes.joined(separator: ", ")
          } else {
            faults = result
          }
        }
      }
      let priorIDs = Set(archivedReplies.filter { $0.module == module }.compactMap {
        $0.identification?.hardware_part_number
      })
      if !priorIDs.isEmpty && !priorIDs.contains(hardware) {
        hardware += "\nEarlier trace · " + priorIDs.sorted().joined(separator: ", ")
      }
      if module == "TCM", !operations.contains(where: { $0.read == .tcm && $0.status == "replied" }),
        archivedReplies.contains(where: { D2Read.tcm.validatedReply($0) != nil }) {
        hardware += "\nEarlier trace · Identification reply"
      }
      return Self(id: module, history: history[module] ?? [], hardware: hardware, faults: faults)
    }
  }
}

enum ShopCodeStatus: String {
  case present = "Reported again"
  case absent = "Absent from this fault list"
  case noReply = "No fault-list reply"
  case identity = "Identification only"
  case unchecked = "Fault list not checked"
  case incomplete = "Fault list inconclusive"
  case noNewerRead = "No later scan confirmed"

  static func compare(_ entry: ElectricalHistory, with read: ParkedControllerRead?) -> Self {
    guard let read else { return .unchecked }
    let day = DateFormatter()
    day.locale = Locale(identifier: "en_US_POSIX")
    // A date-only report has no local time or zone. Wait until that day has ended everywhere.
    day.timeZone = TimeZone(secondsFromGMT: -12 * 3600)
    day.dateFormat = "yyyy-MM-dd"
    day.isLenient = false
    let calendarDay = String(entry.date.prefix(10))
    guard let reportedDay = day.date(from: calendarDay), day.string(from: reportedDay) == calendarDay
    else { return .noNewerRead }
    if entry.date == calendarDay {
      guard day.string(from: read.started_at) > calendarDay else { return .noNewerRead }
    } else {
      let timestamp = #"^[0-9]{4}-[0-9]{2}-[0-9]{2}T(?:[01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](?:[.][0-9]+)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])$"#
      guard entry.date.range(of: timestamp, options: .regularExpression) != nil,
        let reported = caseTimestamp(entry.date), reported < read.started_at else { return .noNewerRead }
    }
    let operations = read.operations.filter { $0.module == entry.module }
    let faults = operations.filter { $0.read == .ecm || $0.read == .tcmFaults }
    guard !faults.isEmpty else {
      let identified = operations.contains { operation in
        guard operation.status == "replied", let kind = operation.read,
          kind == .cem || kind == .tcm else { return false }
        return read.replies.contains { $0.module == entry.module && kind.validatedReply($0) != nil }
      }
      return identified ? .identity : .unchecked
    }
    guard faults.count == 1, let faultRead = faults.first else { return .incomplete }
    switch faultRead.status {
    case "no_reply", "unanswered": return .noReply
    case "not_attempted", "before_send": return .unchecked
    case "replied": break
    default: return .incomplete
    }
    let historicalCode = entry.code.uppercased()
    guard entry.module == "ECM", faultRead.read == .ecm,
      historicalCode.range(of: #"^ECM-[0-9A-F]{4}$"#, options: .regularExpression) != nil else { return .incomplete }
    let replies = read.replies.filter { $0.module == entry.module }
    guard replies.count == 1, let reply = replies.first, D2Read.ecm.validatedReply(reply) != nil,
      reply.response_can_id?.lowercased() == "0x00800021", let codes = reply.dtcs,
      codes.allSatisfy({ $0.range(of: #"^ECM-[0-9A-F]{4}$"#, options: .regularExpression) != nil })
    else { return .incomplete }
    return codes.contains(historicalCode) ? .present : .absent
  }
}

struct ParkedReadRows: View {
  let read: ParkedControllerRead
  var module: String?

  var body: some View {
    VStack(alignment: .leading, spacing: 5) {
      Text("Last parked controller read").font(.headline)
      Text(read.started_at.formatted(date: .abbreviated, time: .shortened))
        .font(.caption).foregroundStyle(.secondary)
      ForEach(Array(read.operations.filter { module == nil || $0.module == module }.enumerated()), id: \.offset) { _, row in
        let details = read.replies.filter { $0.module == row.module }.compactMap { row.read?.validatedReply($0) }.first
        Text(row.status == "replied" ? details.map { row.module + " · " + $0 } ?? row.summary : row.summary)
          .font(.callout)
      }
    }
  }
}

struct ModuleScanResults: View {
  let data: CaseData
  let reports: [ReportArchive.ShopReport]
  let reportError: String?
  var lastControllerRead: ParkedControllerRead?
  var recordDrive: (() -> String?)? = nil
  @ScanState private var recordingError: String?
  @ScanState private var compareCodes = false
  @ScanState private var codeSearch = ""
  @Environment(\.dismiss) private var dismiss

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Module scan results").font(.title2.bold())
        Spacer()
        if let recordDrive {
          Button("Record a drive") { recordingError = recordDrive() }.buttonStyle(.borderedProminent)
        }
        Button("Done") { dismiss() }.keyboardShortcut(.cancelAction)
      }
      if let recordingError { Text(recordingError).foregroundStyle(.orange) }
      if !data.scan_batches.isEmpty || !data.individualD2Reads.isEmpty {
        Text(
          data.namedD2Replies.isEmpty
            ? "No named replies in the imported D2 traces"
            : "Named replies in imported D2 traces: " + data.namedD2Replies.joined(separator: ", ")
        )
        .foregroundStyle(.secondary)
      }
      Divider()
      ScrollView {
        LazyVStack(alignment: .leading, spacing: 16) {
          let history = ElectricalHistory.rows(reports)
          if !history.isEmpty {
            DisclosureGroup("Recheck earlier shop codes (\(history.count))", isExpanded: $compareCodes) {
              VStack(alignment: .leading, spacing: 10) {
                Text(lastControllerRead.map {
                  "Compared with parked scan on " + $0.started_at.formatted(date: .abbreviated, time: .shortened)
                } ?? "No parked controller scan saved yet.")
                  .font(.callout).foregroundStyle(.secondary)
                TextField("Find a code, module or symptom", text: $codeSearch).textFieldStyle(.roundedBorder)
                let matches = history.filter {
                  electricalMatches(codeSearch, in: [$0.code, $0.module, $0.wording, $0.source])
                }
                if matches.isEmpty { Text("No matching shop codes.").foregroundStyle(.secondary) }
                ForEach(matches) { entry in
                  HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 2) {
                      Text(entry.code + " · " + entry.wording)
                      Text(entry.source + " · " + entry.date).font(.caption).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Text(ShopCodeStatus.compare(entry, with: lastControllerRead).rawValue)
                      .font(.callout.bold())
                  }
                  Divider()
                }
              }.padding(.top, 4)
            }
          }
          let comparison = ModuleEvidence.rows(
            reports: reports, read: lastControllerRead, archivedReplies: data.validatedD2Replies)
          if !comparison.isEmpty {
            VStack(alignment: .leading, spacing: 8) {
              Text("\(comparison.count) modules in case records").font(.headline)
              Text(lastControllerRead.map {
                "Latest parked read · " + $0.started_at.formatted(date: .abbreviated, time: .shortened)
              } ?? "No parked read recorded")
              .font(.caption).foregroundStyle(.secondary)
              Grid(alignment: .topLeading, horizontalSpacing: 18, verticalSpacing: 9) {
                GridRow {
                  Text("Module")
                  Text("Shop faults · date")
                  Text("Live hardware ID")
                  Text("Live faults")
                }.font(.caption.bold()).foregroundStyle(.secondary)
                Divider()
                ForEach(comparison) { item in
                  GridRow {
                    Text(item.id).bold()
                      .help(data.modules.first { $0.code == item.id }?.name ?? item.id)
                    VStack(alignment: .leading, spacing: 3) {
                      if item.history.isEmpty { Text("No shop result") }
                      ForEach(Array(item.history.enumerated()), id: \.offset) { _, report in
                        DisclosureGroup {
                          Text(report.source).font(.caption)
                          ForEach(Array(report.row.codes.enumerated()), id: \.offset) { _, code in
                            Text(code.code + " · " + code.description)
                          }
                        } label: {
                          let count = report.row.codes.count
                          Text("\(count) " + (count == 1 ? "code" : "codes") + " · " + report.date)
                        }
                      }
                    }
                    Text(item.hardware).monospacedDigit()
                    Text(item.faults)
                  }.font(.callout)
                }
              }
            }
            Divider()
          }
          if let lastControllerRead {
            DisclosureGroup("Parked read details") { ParkedReadRows(read: lastControllerRead) }
          }
          if let reportError {
            Text("Could not read the shop scan history: " + reportError).foregroundStyle(.orange)
          }
          if !reports.isEmpty {
            DisclosureGroup("Historical shop scans by source") {
              ForEach(Array(reports.enumerated()), id: \.offset) { _, report in
                shopReport(report)
              }
            }
            Divider()
            Text("Imported Volvo D2 traces").font(.headline)
          }
          if data.scan_batches.isEmpty && data.individualD2Reads.isEmpty {
            Text(
              "No Volvo D2 trace has been imported. Use Import trace to view recorded module results."
            )
          }
          ForEach(Array(data.scan_batches.enumerated()), id: \.offset) { _, batch in
            VStack(alignment: .leading, spacing: 8) {
              Text(batch.name).font(.headline)
              DisclosureGroup("Trace source") {
                VStack(alignment: .leading) {
                  if let source = batch.source_uri { Text(source) }
                  Text(
                    batch.data.trace_sha256.map { "SHA-256 " + $0 } ?? "Trace digest unavailable")
                  if let count = batch.data.record_count { Text("\(count) CAN records") }
                }.font(.caption)
              }
              ForEach(D2Read.allCases, id: \.self) { read in
                let rows = batch.data.transactions.filter { $0.read == read }
                Text(read.title).bold()
                if rows.isEmpty { Text("No request in this trace").foregroundStyle(.secondary) }
                transactions(rows)
              }
              let unknown = batch.data.transactions.filter { $0.read == nil }
              if !unknown.isEmpty {
                Text("Unassigned requests").bold()
                transactions(unknown)
              }
            }
            Divider()
          }
          ForEach(Array(data.individualD2Reads.enumerated()), id: \.offset) { _, capture in
            VStack(alignment: .leading, spacing: 4) {
              Text("Individual trace · " + capture.module).font(.headline)
              if capture.module == "CEM" {
                Text(D2Read.cem.reply(capture))
              } else if capture.module == "TCM" {
                Text(D2Read.tcmFaults.validatedReply(capture) ?? D2Read.tcm.reply(capture))
              } else if capture.module == "ECM" {
                Text(D2Read.ecm.reply(capture))
              } else {
                Text("Unrecognized module result")
              }
              Text(capture.trace_sha256.map { "SHA-256 " + $0 } ?? "Trace digest unavailable")
                .font(.caption).foregroundStyle(.secondary)
            }
          }
        }.frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
      }
    }
    .padding().frame(minWidth: 650, idealWidth: 760, minHeight: 360, idealHeight: 550)
  }

  private func shopReport(_ report: ReportArchive.ShopReport) -> some View {
    VStack(alignment: .leading, spacing: 6) {
      Text(report.source).bold()
      Text(report.date).font(.caption).foregroundStyle(.secondary)
      ForEach(Array(report.modules.enumerated()), id: \.offset) { _, row in
        ShopModuleResult(row: row)
      }
      let unlisted = report.unlisted(in: data.modules.map(\.code))
      if !unlisted.isEmpty {
        DisclosureGroup("Not listed in this report") {
          Text(unlisted.joined(separator: ", ")).frame(maxWidth: .infinity, alignment: .leading)
        }.foregroundStyle(.secondary)
      }
    }
  }

  private func transactions(_ rows: [CaseData.Batch.Body.Transaction]) -> some View {
    ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
      VStack(alignment: .leading, spacing: 2) {
        Text(row.outcome)
        if row.read == nil, let operation = row.operation { Text(operation).font(.caption) }
        if let error = row.error { Text(error).foregroundStyle(.secondary) }
        let records = [
          row.request_record.map { "Request #\($0)" },
          row.reply_records.flatMap {
            $0.isEmpty ? nil : "Reply records " + $0.map(String.init).joined(separator: ", ")
          },
          row.status == "replied" ? row.result?.response_can_id : nil,
        ].compactMap { $0 }
        if !records.isEmpty {
          Text(records.joined(separator: " · ")).font(.caption).foregroundStyle(.secondary)
        }
      }.padding(.leading, 8)
    }
  }
}

struct ShopModuleResult: View {
  let row: ReportArchive.ShopReport.ModuleResult

  var body: some View {
    if row.codes.isEmpty {
      Text(row.module + " · 0 codes reported")
    } else {
      DisclosureGroup(
        "\(row.module) · \(row.codes.count) " + (row.codes.count == 1 ? "code" : "codes")
      ) {
        ForEach(Array(row.codes.enumerated()), id: \.offset) { _, fault in
          Text(fault.code + " · " + fault.description).frame(
            maxWidth: .infinity, alignment: .leading)
        }
      }
    }
  }
}
