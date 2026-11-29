import SwiftUI

enum D2Read: String, CaseIterable {
  case cem = "cem_identification"
  case ecm = "ecm_dtcs"

  var title: String {
    switch self {
    case .cem: return "CEM · Hardware identification"
    case .ecm: return "ECM · Trouble codes"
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
    case .ecm:
      if capture?.module == "ECM", capture?.status == "dtcs_reported", let codes = capture?.dtcs {
        return codes.isEmpty
          ? "Replied · 0 codes reported" : "Replied · " + codes.joined(separator: ", ")
      }
    }
    return nil
  }
}

extension CaseData.Batch.Body.Transaction {
  var read: D2Read? { operation.flatMap(D2Read.init(rawValue:)) }

  var outcome: String {
    switch status {
    case "replied": return read?.reply(result) ?? "Reply for unrecognized operation"
    case "unanswered": return "No reply recorded"
    case "invalid_reply": return "Invalid reply"
    case "ambiguous": return "Ambiguous reply"
    case "unsupported": return "Unsupported request"
    default: return status.replacingOccurrences(of: "_", with: " ")
    }
  }
}

extension CaseData {
  var namedD2Replies: [String] {
    var names = Set<String>()
    for capture in individualD2Reads
    where D2Read.allCases.contains(where: { $0.validatedReply(capture) != nil }) {
      names.insert(capture.module)
    }
    for batch in scan_batches {
      for row in batch.data.transactions where row.status == "replied" {
        if let capture = row.result, row.read?.validatedReply(capture) != nil {
          names.insert(capture.module)
        }
      }
    }
    return names.sorted()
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

struct ParkedReadRows: View {
  let read: ParkedControllerRead
  var module: String?

  var body: some View {
    VStack(alignment: .leading, spacing: 5) {
      Text("Last parked controller read").font(.headline)
      Text(read.started_at.formatted(date: .abbreviated, time: .shortened))
        .font(.caption).foregroundStyle(.secondary)
      ForEach(read.operations.filter { module == nil || $0.module == module }, id: \.module) { row in
        let capture = read.replies.first { $0.module == row.module }
        let details = D2Read.allCases.compactMap { $0.validatedReply(capture) }.first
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
  @Environment(\.dismiss) private var dismiss

  var body: some View {
    VStack(alignment: .leading, spacing: 12) {
      HStack {
        Text("Module scan results").font(.title2.bold())
        Spacer()
        Button("Done") { dismiss() }.keyboardShortcut(.cancelAction)
      }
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
          if let lastControllerRead {
            ParkedReadRows(read: lastControllerRead)
            Divider()
          }
          if let reportError {
            Text("Could not read the shop scan history: " + reportError).foregroundStyle(.orange)
          }
          if !reports.isEmpty {
            Text("Historical shop scans").font(.headline)
            ForEach(Array(reports.enumerated()), id: \.offset) { _, report in
              shopReport(report)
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
    }.padding().frame(minWidth: 520, idealWidth: 650, minHeight: 360, idealHeight: 550)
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
