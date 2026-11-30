// Compile with AdapterConnection.swift; this check never enumerates USB.
@main
struct AdapterEdgeCheck {
  static func main() {
    var edge = AdapterEdge()
    func fires(_ count: Int?, _ armed: Bool = true, busy: Bool = false) -> Bool {
      edge.update(count: count, armed: armed, busy: busy)
    }
    precondition(!fires(1)) // Launch with an already attached adapter.
    precondition(!fires(0) && fires(1) && !fires(1)) // Attach and repeated notification.
    precondition(!fires(0) && !fires(1, false)) // Reconnect after arm consumed.
    precondition(!fires(0) && !fires(2) && !fires(1)) // Ambiguous attachment.
    precondition(!fires(0) && !fires(1, busy: true) && !fires(1)) // Never queue a delayed read.
    precondition(!fires(nil) && !fires(1)) // Monitor failure cannot establish a new attachment.
    print("Adapter transition checks passed")
    var recognition = VehicleAttachment()
    precondition(recognition.update(count: 1, busy: false))
    precondition(!recognition.update(count: nil, busy: false))
    precondition(!recognition.update(count: 1, busy: false))
    precondition(!recognition.update(count: 0, busy: true))
    precondition(!recognition.update(count: 1, busy: false))
    precondition(!recognition.update(count: 0, busy: false))
    precondition(recognition.update(count: 1, busy: false))
    precondition(!recognition.update(count: 0, busy: false))
    precondition(!recognition.update(count: 2, busy: false))
    precondition(!recognition.update(count: 1, busy: false))
  }
}
