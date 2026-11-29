import Foundation

@main
struct ParkedBridgeCheck {
  @MainActor static func main() async throws {
    let store = CaseStore()
    store.reload()
    precondition(store.parkedBridge != nil && store.events.isEmpty && store.lastControllerRead == nil)
    store.run("parked-controller-read")
    store.run("parked-controller-read")
    while store.busy { try await Task.sleep(for: .milliseconds(10)) }
    precondition(store.events == ["Started · CEM ID & ECM faults", "CEM ID & ECM faults · partial\nECM did not reply"])
    let freshStore = CaseStore()
    freshStore.reload()
    for current in [store, freshStore] {
      guard let read = current.lastControllerRead else { fatalError("Missing saved parked read") }
      precondition(read.started_at == Date(timeIntervalSinceReferenceDate: 0))
      precondition(read.operations.map(\.status) == ["send_timeout", "not_attempted"])
      precondition(read.operations.last?.summary == "ECM was never attempted.")
      precondition(read.replies.isEmpty && current.data?.captures.isEmpty == true)
    }
  }
}
