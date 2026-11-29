import Foundation

@main
struct ParkedBridgeCheck {
  @MainActor static func main() async throws {
    let store = CaseStore()
    store.reload()
    precondition(store.parkedBridge != nil && store.events.isEmpty)
    store.run("parked-controller-read")
    store.run("parked-controller-read")
    while store.busy { try await Task.sleep(for: .milliseconds(10)) }
    precondition(store.events == ["Started · CEM ID & ECM faults", "CEM ID & ECM faults · partial\nECM did not reply"])
  }
}
