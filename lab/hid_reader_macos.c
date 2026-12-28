// Prints every report from the Pico as macOS' own Xbox driver receives it: "<ns> <40 hex digits>".
// The clock is the same as Python's time.monotonic_ns().
// cc -O2 -o hid_reader_macos hid_reader_macos.c -framework IOKit -framework CoreFoundation
#include <IOKit/hid/IOHIDManager.h>
#include <mach/mach_time.h>
#include <stdio.h>

static mach_timebase_info_data_t tb;
static uint8_t buf[64];

static void on_report(void *c, IOReturn r, void *s, IOHIDReportType t, uint32_t id, uint8_t *d, CFIndex n, uint64_t ts) {
    (void)c; (void)r; (void)s; (void)t; (void)id;
    printf("%llu ", (unsigned long long)((__uint128_t)ts * tb.numer / tb.denom));
    for (CFIndex i = 0; i < n; i++) printf("%02x", d[i]);
    putchar('\n');
    fflush(stdout);
}

int main(void) {
    mach_timebase_info(&tb);
    IOHIDManagerRef m = IOHIDManagerCreate(kCFAllocatorDefault, 0);
    int v = 0x045E, p = 0x028E;
    CFMutableDictionaryRef q = CFDictionaryCreateMutable(NULL, 0, &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    CFDictionarySetValue(q, CFSTR(kIOHIDVendorIDKey), CFNumberCreate(NULL, kCFNumberIntType, &v));
    CFDictionarySetValue(q, CFSTR(kIOHIDProductIDKey), CFNumberCreate(NULL, kCFNumberIntType, &p));
    IOHIDManagerSetDeviceMatching(m, q);
    CFSetRef s = IOHIDManagerCopyDevices(m);
    if (!s || CFSetGetCount(s) != 1) { fprintf(stderr, "The Pico was not found as a controller on this computer.\n"); return 2; }
    IOHIDDeviceRef d; CFSetGetValues(s, (const void **)&d);
    IOReturn r = IOHIDDeviceOpen(d, kIOHIDOptionsTypeNone);
    if (r) { fprintf(stderr, "Cannot open the controller: 0x%x\n", r); return 3; }
    IOHIDDeviceRegisterInputReportWithTimeStampCallback(d, buf, sizeof buf, on_report, NULL);
    IOHIDDeviceScheduleWithRunLoop(d, CFRunLoopGetCurrent(), kCFRunLoopDefaultMode);
    puts("ready"); fflush(stdout);
    CFRunLoopRun();
    return 0;
}
