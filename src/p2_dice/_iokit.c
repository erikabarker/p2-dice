#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/usb/IOUSBLib.h>
#include <libkern/OSByteOrder.h>
#include <stdbool.h>
#include <time.h>

static int64_t number_property(io_service_t service, CFStringRef key) {
    CFTypeRef value = IORegistryEntryCreateCFProperty(service, key, NULL, 0);
    int64_t number = -1;
    if (value) {
        if (CFGetTypeID(value) == CFNumberGetTypeID()) {
            if (!CFNumberGetValue(value, kCFNumberSInt64Type, &number))
                number = -1;
        }
        CFRelease(value);
    }
    return number;
}

static PyObject *io_error(const char *operation, int32_t status) {
    return PyErr_Format(PyExc_OSError, "%s failed (0x%08x)", operation, (unsigned int)status);
}

typedef IOUSBDeviceInterface **USBDevice;

static USBDevice device_interface(io_service_t service, IOCFPlugInInterface ***plugin) {
    SInt32 score;
    IOReturn status = IOCreatePlugInInterfaceForService(
        service, kIOUSBDeviceUserClientTypeID, kIOCFPlugInInterfaceID, plugin, &score);
    if (status != kIOReturnSuccess) {
        io_error("Creating USB device plug-in", status);
        return NULL;
    }
    USBDevice device = NULL;
    HRESULT query = (**plugin)->QueryInterface(
        *plugin, CFUUIDGetUUIDBytes(kIOUSBDeviceInterfaceID100), (LPVOID *)&device);
    if (query != S_OK || !device) {
        IODestroyPlugInInterface(*plugin);
        io_error("Querying USB device interface", query);
        return NULL;
    }
    return device;
}

static IOUSBConfigurationDescriptorPtr configuration_at(USBDevice device, UInt8 index) {
    IOUSBConfigurationDescriptorPtr descriptor = NULL;
    IOReturn status = (*device)->GetConfigurationDescriptorPtr(device, index, &descriptor);
    if (status != kIOReturnSuccess) {
        io_error("Getting configuration descriptor", status);
        return NULL;
    }
    if (!descriptor || descriptor->bLength < 9 || descriptor->bDescriptorType != 2 ||
        OSSwapLittleToHostInt16(descriptor->wTotalLength) < descriptor->bLength) {
        PyErr_SetString(PyExc_ValueError, "invalid configuration descriptor header");
        return NULL;
    }
    return descriptor;
}

static PyObject *configurations(io_service_t service) {
    IOCFPlugInInterface **plugin = NULL;
    USBDevice device = device_interface(service, &plugin);
    if (!device)
        return NULL;
    UInt8 count = 0;
    PyObject *result = NULL;
    IOReturn status = (*device)->GetNumberOfConfigurations(device, &count);
    if (status != kIOReturnSuccess) {
        io_error("Getting configuration count", status);
        goto done;
    }
    if (!count) {
        PyErr_SetString(PyExc_ValueError, "device advertises zero configurations");
        goto done;
    }
    result = PyList_New(count);
    if (!result)
        goto done;
    for (int index = 0; index < count; index++) {
        IOUSBConfigurationDescriptorPtr descriptor = configuration_at(device, index);
        if (!descriptor) {
            Py_CLEAR(result);
            break;
        }
        // The SDK owns this buffer and specifies its extent in USB bus byte order.
        PyObject *data = PyBytes_FromStringAndSize(
            (const char *)descriptor, OSSwapLittleToHostInt16(descriptor->wTotalLength));
        if (!data) {
            Py_CLEAR(result);
            break;
        }
        PyList_SET_ITEM(result, index, data);
    }
done:
    (*device)->Release(device);
    IODestroyPlugInInterface(plugin);
    return result;
}

static bool is_dice(io_service_t service) {
    return number_property(service, CFSTR(kUSBVendorID)) == 0x17aa &&
           number_property(service, CFSTR(kUSBProductID)) == 0xd1ce;
}

static int append_device(PyObject *devices, io_service_t service) {
    if (!is_dice(service))
        return 0;

    int64_t usb = number_property(service, CFSTR(kUSBStandardVersion));
    int64_t release = number_property(service, CFSTR(kUSBDeviceReleaseNumber));
    if (usb < 0 || usb > UINT16_MAX || release < 0 || release > UINT16_MAX) {
        PyErr_SetString(PyExc_OSError, "USB revision properties unavailable");
        return -1;
    }
    int64_t location = number_property(service, CFSTR(kUSBHostPropertyLocationID));
    int64_t address = number_property(service, CFSTR(kUSBHostDevicePropertyAddress));
    int bus = location != -1 && location != 0 && location >= INT32_MIN && location <= UINT32_MAX
              ? (int)((uint32_t)location >> 24) : -1;
    PyObject *configs = configurations(service);
    if (!configs)
        return -1;
    PyObject *row = Py_BuildValue("(iiiiiiN)", 0x17aa, 0xd1ce, (int)usb,
                                  (int)release, bus, address >= 0 && address <= 127 ? (int)address : -1,
                                  configs);
    if (!row)
        return -1;
    int status = PyList_Append(devices, row);
    Py_DECREF(row);
    return status;
}

static io_iterator_t device_iterator(void) {
    CFMutableDictionaryRef match = IOServiceMatching(kIOUSBHostDeviceClassName);
    if (!match) {
        PyErr_NoMemory();
        return IO_OBJECT_NULL;
    }
    io_iterator_t iter = IO_OBJECT_NULL;
    IOReturn status = IOServiceGetMatchingServices(kIOMainPortDefault, match, &iter);
    if (status != kIOReturnSuccess) {
        io_error("Matching USB devices", status);
        return IO_OBJECT_NULL;
    }
    return iter;
}

static PyObject *devices(PyObject *self, PyObject *args) {
    io_iterator_t iter = device_iterator();
    // IOKit can report a successful empty match with a null iterator.
    if (!iter)
        return PyErr_Occurred() ? NULL : PyList_New(0);

    PyObject *result = PyList_New(0);
    if (result) {
        io_service_t service;
        while ((service = IOIteratorNext(iter)) != IO_OBJECT_NULL) {
            int appended = append_device(result, service);
            IOObjectRelease(service);
            if (appended < 0) {
                Py_CLEAR(result);
                break;
            }
        }
        if (result && !IOIteratorIsValid(iter)) {
            PyErr_SetString(PyExc_OSError, "USB device list changed during inventory");
            Py_CLEAR(result);
        }
    }
    IOObjectRelease(iter);
    return result;
}

static io_service_t unique_match(io_iterator_t iter, bool (*match)(io_service_t), const char *name) {
    io_service_t selected = IO_OBJECT_NULL;
    io_service_t service;
    while ((service = IOIteratorNext(iter)) != IO_OBJECT_NULL) {
        if (!match(service)) {
            IOObjectRelease(service);
            continue;
        }
        if (selected) {
            IOObjectRelease(service);
            IOObjectRelease(selected);
            selected = IO_OBJECT_NULL;
            PyErr_Format(PyExc_OSError, "Multiple matching %s", name);
            break;
        }
        selected = service;
    }
    if (!IOIteratorIsValid(iter)) {
        if (selected)
            IOObjectRelease(selected);
        selected = IO_OBJECT_NULL;
        PyErr_Format(PyExc_OSError, "%s list changed during discovery", name);
    } else if (!selected && !PyErr_Occurred()) {
        PyErr_Format(PyExc_OSError, "No matching %s", name);
    }
    IOObjectRelease(iter);
    return selected;
}

static bool is_interface_zero(io_service_t service) {
    return IOObjectConformsTo(service, kIOUSBHostInterfaceClassName) &&
           number_property(service, CFSTR(kUSBInterfaceNumber)) == 0;
}

static bool select_rfc_configuration(USBDevice device) {
    UInt8 count;
    IOReturn status = (*device)->GetNumberOfConfigurations(device, &count);
    if (status != kIOReturnSuccess) {
        io_error("Getting configuration count", status);
        return false;
    }
    for (int index = 0; index < count; index++) {
        IOUSBConfigurationDescriptorPtr descriptor = configuration_at(device, index);
        if (!descriptor)
            return false;
        if (descriptor->bConfigurationValue == 1) {
            status = (*device)->SetConfiguration(device, 1);
            if (status == kIOReturnSuccess)
                return true;
            io_error("Selecting DiCE configuration 1", status);
            return false;
        }
    }
    PyErr_SetString(PyExc_OSError, "DiCE does not advertise USB configuration 1");
    return false;
}

static bool ensure_rfc_configuration(USBDevice device, USBDevice *restore) {
    UInt8 active;
    IOReturn status = (*device)->GetConfiguration(device, &active);
    if (status != kIOReturnSuccess) {
        io_error("Reading active USB configuration", status);
        return false;
    }
    if (active == 0) {
        status = (*device)->USBDeviceOpen(device);
        if (status != kIOReturnSuccess) {
            io_error("Opening DiCE USB device without seizing it", status);
            return false;
        }
        // Another owner may have configured the adapter between the read and the open.
        status = (*device)->GetConfiguration(device, &active);
        if (status != kIOReturnSuccess)
            io_error("Rechecking active USB configuration", status);
        else if (active == 0 && select_rfc_configuration(device)) {
            if (restore) {
                // Retain the non-seizing device open only when we changed configuration.
                (*device)->AddRef(device);
                *restore = device;
                return true;
            }
            active = 1;
        }
        status = (*device)->USBDeviceClose(device);
        if (status != kIOReturnSuccess && !PyErr_Occurred())
            io_error("Closing DiCE USB device", status);
        if (PyErr_Occurred())
            return false;
    }
    if (active != 1) {
        PyErr_Format(PyExc_OSError, "Unexpected active DiCE configuration %u", (unsigned)active);
        return false;
    }
    return true;
}

static io_iterator_t active_interfaces(USBDevice device, USBDevice *restore) {
    if (!ensure_rfc_configuration(device, restore))
        return IO_OBJECT_NULL;
    IOUSBFindInterfaceRequest request = {
        kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare, kIOUSBFindInterfaceDontCare, 0
    };
    io_iterator_t iter = IO_OBJECT_NULL;
    IOReturn status = (*device)->CreateInterfaceIterator(device, &request, &iter);
    if (status != kIOReturnSuccess) {
        io_error("Enumerating active USB interfaces", status);
        return IO_OBJECT_NULL;
    }
    if (!iter)
        PyErr_SetString(PyExc_OSError, "No matching active DiCE interface 0");
    return iter;
}

static io_service_t rfc_interface(USBDevice *restore) {
    io_iterator_t devices = device_iterator();
    if (!devices) {
        if (!PyErr_Occurred())
            PyErr_SetString(PyExc_OSError, "No matching DiCE USB device (17aa:d1ce)");
        return IO_OBJECT_NULL;
    }
    io_service_t device = unique_match(devices, is_dice, "DiCE USB device (17aa:d1ce)");
    if (!device)
        return IO_OBJECT_NULL;
    IOCFPlugInInterface **plugin = NULL;
    USBDevice usb = device_interface(device, &plugin);
    IOObjectRelease(device);
    if (!usb)
        return IO_OBJECT_NULL;
    io_iterator_t interfaces = active_interfaces(usb, restore);
    (*usb)->Release(usb);
    IODestroyPlugInInterface(plugin);
    return interfaces ? unique_match(interfaces, is_interface_zero, "active DiCE interface 0") : IO_OBJECT_NULL;
}

typedef IOUSBInterfaceInterface182 **USBInterface;

static bool check_interface(USBInterface usb) {
    UInt8 config, number, alternate, endpoints;
    IOReturn status = (*usb)->GetConfigurationValue(usb, &config);
    if (status == kIOReturnSuccess)
        status = (*usb)->GetInterfaceNumber(usb, &number);
    if (status == kIOReturnSuccess)
        status = (*usb)->GetAlternateSetting(usb, &alternate);
    if (status == kIOReturnSuccess)
        status = (*usb)->GetNumEndpoints(usb, &endpoints);
    if (status != kIOReturnSuccess) {
        io_error("Inspecting active interface", status);
        return false;
    }
    if (config != 1 || number != 0 || alternate != 0 || endpoints != 2) {
        PyErr_SetString(PyExc_OSError, "Expected configuration 1, interface 0, alternate 0, two pipes");
        return false;
    }
    return true;
}

static bool find_rfc_pipes(USBInterface usb, UInt8 *input, UInt8 *output) {
    for (UInt8 pipe = 1; pipe <= 2; pipe++) {
        UInt8 direction, number, type, interval;
        UInt16 packet;
        IOReturn status = (*usb)->GetPipeProperties(
            usb, pipe, &direction, &number, &type, &packet, &interval);
        if (status != kIOReturnSuccess) {
            io_error("Inspecting active pipe", status);
            return false;
        }
        if (number == 1 && type == kUSBBulk && packet == 512) {
            if (direction == kUSBIn)
                *input = pipe;
            if (direction == kUSBOut)
                *output = pipe;
        }
    }
    if (!*input || !*output) {
        PyErr_SetString(PyExc_OSError, "Expected bulk IN 0x81 and OUT 0x01 with 512-byte packets");
        return false;
    }
    return true;
}

static PyObject *exchange_rfc_version(USBInterface usb, UInt8 input, UInt8 output) {
    UInt8 request[] = {0xb5, 0x02, 0x00, 0x20, 0x00, 0x69};
    IOReturn status = (*usb)->WritePipeTO(usb, output, request, sizeof(request), 1000, 1000);
    if (status != kIOReturnSuccess)
        return io_error("RFC version OUT transfer", status);

    const uint64_t ms = 1000000;
    uint64_t deadline = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW) + 2000 * ms;
    UInt8 reply[10];
    size_t used = 0;
    for (int reads = 0; reads < 16 && used < sizeof(reply); reads++) {
        uint64_t now = clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW);
        if (now >= deadline)
            return PyErr_Format(PyExc_TimeoutError, "RFC version IN deadline after %zu bytes", used);
        UInt32 timeout = (UInt32)((deadline - now + ms - 1) / ms);
        UInt8 packet[512];
        UInt32 size = sizeof(packet);
        status = (*usb)->ReadPipeTO(usb, input, packet, &size, timeout, timeout);
        if (status != kIOReturnSuccess)
            return io_error("RFC version IN transfer", status);
        if (clock_gettime_nsec_np(CLOCK_MONOTONIC_RAW) > deadline)
            return PyErr_Format(PyExc_TimeoutError, "RFC version IN exceeded its deadline");
        if (size > sizeof(reply) - used)
            return PyErr_Format(PyExc_ValueError, "unexpected trailing bytes in RFC version reply");
        memcpy(reply + used, packet, size);
        used += size;
    }
    return PyBytes_FromStringAndSize((const char *)reply, (Py_ssize_t)used);
}

static bool claim_interface(USBInterface usb, UInt8 *input, UInt8 *output) {
    if (!check_interface(usb))
        return false;
    IOReturn status = (*usb)->USBInterfaceOpen(usb);
    if (status != kIOReturnSuccess) {
        io_error("Opening DiCE interface without seizing it", status);
        return false;
    }
    if (check_interface(usb) && find_rfc_pipes(usb, input, output))
        return true;
    (*usb)->USBInterfaceClose(usb);
    return false;
}

static PyObject *read_from_interface(USBInterface usb) {
    UInt8 input = 0, output = 0;
    if (!claim_interface(usb, &input, &output))
        return NULL;
    PyObject *reply = exchange_rfc_version(usb, input, output);
    IOReturn status = (*usb)->USBInterfaceClose(usb);
    if (status != kIOReturnSuccess && reply) {
        Py_DECREF(reply);
        return io_error("Closing DiCE interface", status);
    }
    return reply;
}

static USBInterface lookup_interface(USBDevice *restore) {
    io_service_t service = rfc_interface(restore);
    if (!service)
        return NULL;
    IOCFPlugInInterface **plugin = NULL;
    SInt32 score;
    IOReturn status = IOCreatePlugInInterfaceForService(
        service, kIOUSBInterfaceUserClientTypeID, kIOCFPlugInInterfaceID, &plugin, &score);
    IOObjectRelease(service);
    if (status != kIOReturnSuccess) {
        io_error("Creating USB interface plug-in", status);
        return NULL;
    }
    USBInterface usb = NULL;
    HRESULT query = (*plugin)->QueryInterface(
        plugin, CFUUIDGetUUIDBytes(kIOUSBInterfaceInterfaceID182), (LPVOID *)&usb);
    IODestroyPlugInInterface(plugin);
    if (query != S_OK || !usb) {
        io_error("Querying USB interface", query);
        return NULL;
    }
    return usb;
}

static PyObject *rfc_version_reply(PyObject *self, PyObject *args) {
    USBInterface usb = lookup_interface(NULL);
    if (!usb)
        return NULL;
    PyObject *reply = read_from_interface(usb);
    (*usb)->Release(usb);
    return reply;
}

typedef enum { STORED_READ, PRECLEAR_READ, CLEAR_EMISSIONS, TRIP_READ, IDENTITY_READ } EngineOperation;

typedef struct {
    PyObject_HEAD
    USBInterface usb;
    EngineOperation operation;
    bool clear_attempted;
    USBDevice restore;
    UInt8 input, output;
} EngineLink;

static IOReturn restore_configuration(USBDevice device) {
    if (!device)
        return kIOReturnSuccess;
    IOReturn status = (*device)->SetConfiguration(device, 0);
    IOReturn closed = (*device)->USBDeviceClose(device);
    (*device)->Release(device);
    return status != kIOReturnSuccess ? status : closed;
}

static IOReturn release_link(EngineLink *self) {
    if (!self->usb)
        return kIOReturnSuccess;
    USBInterface usb = self->usb;
    self->usb = NULL;
    IOReturn status = (*usb)->USBInterfaceClose(usb);
    (*usb)->Release(usb);
    IOReturn restored = restore_configuration(self->restore);
    self->restore = NULL;
    return status == kIOReturnSuccess ? restored : status;
}

static void link_dealloc(EngineLink *self) {
    release_link(self);
    PyObject_Del(self);
}

static bool link_is_open(EngineLink *self) {
    if (self->usb)
        return true;
    PyErr_SetString(PyExc_ValueError, "DiCE engine link is closed");
    return false;
}

static PyObject *link_enter(EngineLink *self, PyObject *args) {
    if (!link_is_open(self))
        return NULL;
    return Py_NewRef((PyObject *)self);
}

static PyObject *link_exit(EngineLink *self, PyObject *args) {
    PyObject *exception_type, *exception, *traceback;
    if (!PyArg_UnpackTuple(args, "__exit__", 3, 3, &exception_type, &exception, &traceback))
        return NULL;
    IOReturn status = release_link(self);
    if (status != kIOReturnSuccess && exception_type == Py_None)
        return io_error("Closing DiCE engine link", status);
    Py_RETURN_NONE;
}

static PyObject *link_read(EngineLink *self, PyObject *arg) {
    if (!PyLong_Check(arg))
        return PyErr_Format(PyExc_TypeError, "timeout_ms must be an integer");
    long timeout = PyLong_AsLong(arg);
    if (PyErr_Occurred() || !link_is_open(self))
        return NULL;
    if (timeout <= 0 || (unsigned long)timeout > UINT32_MAX)
        return PyErr_Format(PyExc_ValueError, "timeout_ms must be a positive 32-bit integer");
    UInt8 packet[512];
    UInt32 size = sizeof(packet);
    IOReturn status = (*self->usb)->ReadPipeTO(
        self->usb, self->input, packet, &size, (UInt32)timeout, (UInt32)timeout);
    if (status == kIOReturnTimeout || status == kIOUSBTransactionTimeout)
        return PyErr_Format(PyExc_TimeoutError, "DiCE engine IN transfer timed out");
    if (status != kIOReturnSuccess)
        return io_error("DiCE engine IN transfer", status);
    if (size > sizeof(packet))
        return PyErr_Format(PyExc_OSError, "Invalid DiCE engine IN transfer length");
    return PyBytes_FromStringAndSize((const char *)packet, size);
}

static bool obd_request(EngineLink *link, const UInt8 *body, Py_ssize_t length) {
    static const UInt8 tester_header[] = {0x68, 0x6a, 0xf1};
    if (length < 10 || length > 12 || body[2] != length - 2 || body[3] ||
        memcmp(body + 6, tester_header, sizeof(tester_header)) != 0)
        return false;
    unsigned tag = body[4] | (unsigned)body[5] << 8;
    UInt8 service = body[9];
    if (link->operation == IDENTITY_READ)
        return length == 11 && ((tag == 0 && service == 9 && body[10] == 2) ||
                                (tag == 1 && service == 1 && body[10] == 0));
    if (link->operation == STORED_READ)
        return length == 10 && service == 3 && tag == 0;
    if (link->operation == CLEAR_EMISSIONS)
        return length == 10 && service == 4 && tag == 0 && !link->clear_attempted;
    if (link->operation == TRIP_READ) {
        if (length != 11 || service != 1)
            return false;
        switch (body[10]) {
            case 0x00: case 0x20: case 0x40:
            case 0x03: case 0x05: case 0x06: case 0x07:
            case 0x04: case 0x0c: case 0x0d: case 0x0f: case 0x10: case 0x11:
            case 0x13: case 0x15: case 0x34:
            case 0x42: case 0x49: case 0x4a: case 0x4c: case 0x5e:
                return true;
        }
        return false;
    }
    if (tag > 257)
        return false;
    switch (service) {
        case 3: case 7: return length == 10;
        case 1: return length == 11 && body[10] == 1;
        case 2: return length == 12 && body[10] <= 0xfe && body[11] == 0;
    }
    return false;
}

static bool engine_request(EngineLink *link, const UInt8 *frame, Py_ssize_t size) {
    if (size < 6 || size > 32 || frame[0] != 0xb5 ||
        ((unsigned)frame[1] | (unsigned)frame[2] << 8) != size - 4 ||
        frame[3] != (UInt8)(0x69 + frame[0] + frame[1] + frame[2]))
        return false;
    UInt8 sum = 0x69;
    for (Py_ssize_t i = 4; i < size - 1; i++)
        sum += frame[i];
    if (sum != frame[size - 1])
        return false;

    const UInt8 *body = frame + 4;
    Py_ssize_t length = size - 5;
    switch (body[0]) {
        case 0x00: case 0x50: case 0x51:
            return length == 1;
        case 0x30:
            return length == 2 && body[1] == 0;
        case 0x31: case 0x32: case 0x33: case 0x37:
            return length == 2;
        case 0x34:
            if (length != 7 || body[5] || body[6])
                return false;
            switch (body[2]) {
                case 0:
                    return body[3] == 0xa0 && body[4] == 0x28;
                case 1: case 2: case 4:
                    return body[3] == 1 && body[4] == 0;
                case 0x1a:
                    return body[3] == 0 && body[4] == 0;
            }
            return false;
        case 0x3b: {
            static const UInt8 zero_filter[24] = {0};
            return length == 27 && body[2] == 1 &&
                   memcmp(body + 3, zero_filter, sizeof(zero_filter)) == 0;
        }
        case 0x3c:
            return length == 3;
        case 0x86:
            return length == 3 && body[2] == 0x33;
        case 0x84:
            return obd_request(link, body, length);
    }
    return false;
}

static PyObject *link_write(EngineLink *self, PyObject *frame) {
    if (!link_is_open(self))
        return NULL;
    char *data;
    Py_ssize_t size;
    if (PyBytes_AsStringAndSize(frame, &data, &size) < 0)
        return NULL;
    if (!engine_request(self, (const UInt8 *)data, size))
        return PyErr_Format(PyExc_ValueError, "Unexpected frame for %s",
                            self->operation == IDENTITY_READ ? "vehicle recognition" :
                            self->operation == STORED_READ ? "stored-code read" :
                            self->operation == PRECLEAR_READ ? "pre-clear capture" :
                            self->operation == TRIP_READ ? "trip recording" : "emissions clear");
    // An unsuccessful USB completion can still mean the ECU received the request.
    if (self->operation == CLEAR_EMISSIONS && (UInt8)data[4] == 0x84)
        self->clear_attempted = true;
    IOReturn status = (*self->usb)->WritePipeTO(
        self->usb, self->output, data, (UInt32)size, 1000, 1000);
    if (status == kIOReturnTimeout || status == kIOUSBTransactionTimeout)
        return PyErr_Format(PyExc_TimeoutError, "DiCE engine OUT transfer timed out");
    if (status != kIOReturnSuccess)
        return io_error("DiCE engine OUT transfer", status);
    Py_RETURN_NONE;
}

static PyMethodDef link_methods[] = {
    {"__enter__", (PyCFunction)link_enter, METH_NOARGS, NULL},
    {"__exit__", (PyCFunction)link_exit, METH_VARARGS, NULL},
    {"read", (PyCFunction)link_read, METH_O, NULL},
    {"write", (PyCFunction)link_write, METH_O, NULL},
    {NULL, NULL, 0, NULL}
};

static PyTypeObject link_type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "p2_dice._iokit._EngineLink",
    .tp_basicsize = sizeof(EngineLink),
    .tp_flags = Py_TPFLAGS_DEFAULT,
    .tp_dealloc = (destructor)link_dealloc,
    .tp_methods = link_methods,
};

static PyObject *engine_link_from_interface(USBInterface usb, EngineOperation operation) {
    UInt8 input = 0, output = 0;
    if (!claim_interface(usb, &input, &output)) {
        (*usb)->Release(usb);
        return NULL;
    }
    EngineLink *link = PyObject_New(EngineLink, &link_type);
    if (!link) {
        (*usb)->USBInterfaceClose(usb);
        (*usb)->Release(usb);
        return NULL;
    }
    link->usb = usb;
    link->operation = operation;
    link->clear_attempted = false;
    link->restore = NULL;
    link->input = input;
    link->output = output;
    return (PyObject *)link;
}

static PyObject *open_engine_link(EngineOperation operation) {
    USBDevice restore = NULL;
    USBInterface usb = lookup_interface(&restore);
    PyObject *link = usb ? engine_link_from_interface(usb, operation) : NULL;
    if (link)
        ((EngineLink *)link)->restore = restore;
    else
        restore_configuration(restore);
    return link;
}

static PyObject *engine_link(PyObject *self, PyObject *args) {
    return open_engine_link(STORED_READ);
}

static PyObject *preclear_link(PyObject *self, PyObject *args) {
    return open_engine_link(PRECLEAR_READ);
}

static PyObject *identity_link(PyObject *self, PyObject *args) {
    return open_engine_link(IDENTITY_READ);
}

static PyObject *trip_link(PyObject *self, PyObject *args) {
    return open_engine_link(TRIP_READ);
}

static PyObject *clear_emissions_link(PyObject *self, PyObject *args) {
    return open_engine_link(CLEAR_EMISSIONS);
}

static PyMethodDef methods[] = {
    {"identity_link", identity_link, METH_NOARGS, "Claim DiCE for a VIN and supported-PID read."},
    {"trip_link", trip_link, METH_NOARGS, "Claim a DiCE interface for fixed Mode 01 trip readings."},
    {"preclear_link", preclear_link, METH_NOARGS, "Claim a DiCE interface for pre-clear readings."},
    {"clear_emissions_link", clear_emissions_link, METH_NOARGS, "Claim a DiCE interface for one emissions clear."},
    {"engine_link", engine_link, METH_NOARGS, "Claim one DiCE interface for engine diagnostics."},
    {"devices", devices, METH_NOARGS, "Read cached descriptors for matching DiCE adapters."},
    {"rfc_version_reply", rfc_version_reply, METH_NOARGS, "Read exactly one DiCE RFC version reply."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, .m_name = "_iokit", .m_size = -1, .m_methods = methods
};

PyMODINIT_FUNC PyInit__iokit(void) {
    if (PyType_Ready(&link_type) < 0)
        return NULL;
    return PyModule_Create(&module);
}
