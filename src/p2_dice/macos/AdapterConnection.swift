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
