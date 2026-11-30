import Foundation

@main
struct ParkedBridgeCheck {
  @MainActor static func main() async throws {
    var connected = true
    let store = CaseStore(adapterCount: { connected ? 1 : 0 })
    store.adapters = 1
    store.recognizedVehicle = .noReply
    store.sessionStatus = "Reading emissions data…"
    precondition(store.connectionLabel == store.sessionStatus)
    store.recognizedVehicle = .matched
    store.sessionStatus = "Read failed"
    precondition(store.connectionLabel == "Read failed")
    store.sessionStatus = ""
    precondition(store.connectionLabel == "This XC70 · VIN confirmed")
    store.armed = false
    store.reload()
    precondition(store.parkedBridge != nil && store.events.isEmpty && store.lastControllerRead == nil)
    store.run("parked-controller-read")
    store.run("parked-controller-read")
    while store.busy { try await Task.sleep(for: .milliseconds(10)) }
    let label = store.parkedReadLabel
    precondition(store.events == ["Started · \(label)", "\(label) · partial\nECM did not reply"])
    precondition(store.returnedAdapterForScan == nil)
    store.adapters = 0
    store.run("parked-collect")
    while store.busy { try await Task.sleep(for: .milliseconds(10)) }
    precondition(store.events.last == "Collect parked results · partial\nECM did not reply")
    precondition(store.returnedAdapterForScan == Date(timeIntervalSinceReferenceDate: 0))
    connected = false
    store.run("parked-collect")
    while store.busy { try await Task.sleep(for: .milliseconds(10)) }
    precondition(store.returnedAdapterForScan == nil)
    connected = true
    store.adapters = 1
    // Recovery can return a prior handoff receipt or a discovery that failed its evidence hash check.
    for _ in 0..<2 {
      store.run("parked-collect")
      while store.busy { try await Task.sleep(for: .milliseconds(10)) }
      precondition(store.returnedScan == Date(timeIntervalSinceReferenceDate: 0))
      precondition(store.returnedAdapterForScan == nil)
    }
    let freshStore = CaseStore()
    freshStore.reload()
    precondition(freshStore.returnedAdapterForScan == nil)
    for current in [store, freshStore] {
      guard let read = current.lastControllerRead else { fatalError("Missing saved parked read") }
      precondition(read.started_at == Date(timeIntervalSinceReferenceDate: 0))
      precondition(read.operations.map(\.status) == ["send_timeout", "not_attempted"])
      precondition(read.operations.last?.summary == "ECM was never attempted.")
      precondition(read.replies.isEmpty && current.data?.captures.isEmpty == true)
    }
  }
}
