import Foundation
import IOKit

struct AdapterEdge {
  private(set) var previous: Int?
  mutating func update(count: Int?, armed: Bool, busy: Bool) -> Bool {
    defer { previous = count }
    return previous == 0 && count == 1 && armed && !busy
  }
}

func diceCount() -> Int? {
  guard let match = IOServiceMatching("IOUSBHostDevice") else { return nil }
  let properties = match as NSMutableDictionary
  properties[kIOPropertyMatchKey] = ["idVendor": 0x17aa, "idProduct": 0xd1ce]
  var iterator: io_iterator_t = 0
  guard IOServiceGetMatchingServices(kIOMainPortDefault, properties, &iterator) == KERN_SUCCESS
  else { return nil }
  if iterator == IO_OBJECT_NULL { return 0 }
  defer { IOObjectRelease(iterator) }
  var count = 0
  while true {
    let next = IOIteratorNext(iterator)
    if next == 0 { break }
    count += 1
    IOObjectRelease(next)
  }
  return IOIteratorIsValid(iterator) != 0 ? count : nil
}

struct VehicleAttachment {
  private var consumed = false

  mutating func update(count: Int?, busy: Bool) -> Bool {
    guard let count else { return false }
    if count == 0 {
      if !busy { consumed = false }
      return false
    }
    if count != 1 || busy {
      consumed = true
      return false
    }
    guard !consumed else { return false }
    consumed = true
    return true
  }
}

enum VehicleRecognition: String {
  case matched, differentVehicle = "different_vehicle", unidentified = "vehicle_replied"
  case noReply = "no_reply", unavailable

  var label: String {
    switch self {
    case .matched: return "This XC70 · VIN confirmed"
    case .differentVehicle: return "Different vehicle · VIN does not match this case"
    case .unidentified: return "Vehicle responding · VIN unconfirmed"
    case .noReply: return "DiCE connected · No vehicle response"
    case .unavailable: return "DiCE connected · Vehicle check unavailable"
    }
  }
}
