import SwiftUI

private typealias ViewState<Value> = SwiftUI.State<Value>

struct ServiceCommands: View {
  @ObservedObject var store: CaseStore
  @Environment(\.dismiss) private var dismiss
  @ViewState private var confirmClear = false

  var body: some View {
    VStack(alignment: .leading, spacing: 16) {
      HStack {
        Text("Service commands").font(.title2.bold())
        Spacer()
        Button("Done") { dismiss() }.keyboardShortcut(.cancelAction)
      }
      GroupBox("Emissions codes") {
        VStack(alignment: .leading, spacing: 8) {
          Text("Park the car, turn the key to II, and leave the engine off.")
          Text("This clears generic emissions codes and freeze-frame data and resets emissions monitor readiness.")
            .foregroundStyle(.secondary)
          HStack {
            Button("Clear emissions codes…") { confirmClear = true }
              .disabled(!store.canClearEmissions)
            if store.clearingEmissions {
              ProgressView().controlSize(.small)
              Text("Capturing and verifying emissions data…")
            } else if !store.canClearEmissions {
              Text(store.busy ? "Another case operation is active" : store.connectionLabel)
                .foregroundStyle(.secondary)
            }
          }
        }.frame(maxWidth: .infinity, alignment: .leading)
      }
      if let error = store.emissionsClearError {
        Text(error).foregroundStyle(.secondary).textSelection(.enabled)
      }
      if let result = store.lastEmissionsClear, !store.clearingEmissions {
        ScrollView {
          VStack(alignment: .leading, spacing: 8) {
            Text(result.status == "confirmed" ? "Clear confirmed" : "Clear incomplete").font(.headline)
            Text(result.time).font(.caption).foregroundStyle(.secondary)
            Text(result.summary)
            if let ack = result.ack {
              Text("Acknowledged by \(ack.source) · \(ack.time)").font(.caption)
                .foregroundStyle(.secondary)
            }
            if let error = result.clear_error { Text(error).foregroundStyle(.secondary) }
            if let before = result.before { capture("Before capture", before) }
            if let after = result.after { capture("After capture", after) }
          }.frame(maxWidth: .infinity, alignment: .leading).textSelection(.enabled)
        }
      } else {
        Spacer(minLength: 0)
      }
    }
    .padding(20)
    .frame(width: 540, height: 390)
    .onAppear { store.loadEmissionsClear() }
    .confirmationDialog("Clear emissions codes?", isPresented: $confirmClear, titleVisibility: .visible) {
      Button("Clear emissions codes", role: .destructive) { store.clearEmissions() }
      Button("Cancel", role: .cancel) {}
    } message: {
      Text(
        "The clear erases stored and pending emissions codes and their freeze-frame data. Readiness monitors need to run again. The app saves a complete before capture before sending one clear request, then reads the ECU again."
      )
    }
  }

  private func capture(_ title: String, _ evidence: CaseStore.EmissionsClear.Capture) -> some View {
    DisclosureGroup("\(title) · \(evidence.status)") {
      Text(evidence.time).font(.caption).foregroundStyle(.secondary)
      Text(evidence.summary)
    }
  }
}
