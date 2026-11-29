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
  }
}
