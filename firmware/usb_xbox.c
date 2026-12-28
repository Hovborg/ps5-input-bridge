// The USB side: a wired Xbox 360 controller (045E:028E) with one report at a time.
// The descriptors follow Stadia_Pico_PS5 by Björn Brorsson (MIT), which is made for the Brook Wingman P5.
// See ../THIRD_PARTY_NOTICES.md.
#include "usb_xbox.h"
#include <string.h>
#include "device/usbd_pvt.h"
#include "tusb.h"

#define EP_IN 0x81
#define EP_OUT 0x02

static const tusb_desc_device_t device = {
    .bLength = sizeof(tusb_desc_device_t), .bDescriptorType = TUSB_DESC_DEVICE, .bcdUSB = 0x0200,
    .bDeviceClass = 0xFF, .bDeviceSubClass = 0xFF, .bDeviceProtocol = 0xFF,
    .bMaxPacketSize0 = CFG_TUD_ENDPOINT0_SIZE,
    .idVendor = 0x045E, .idProduct = 0x028E, .bcdDevice = 0x0114,
    .iManufacturer = 1, .iProduct = 2, .iSerialNumber = 3, .bNumConfigurations = 1,
};

static const uint8_t configuration[] = {
    9, TUSB_DESC_CONFIGURATION, 49, 0, 1, 1, 0, 0x80, 250,          // 500 mA like the original
    9, TUSB_DESC_INTERFACE, 0, 0, 2, 0xFF, 0x5D, 0x01, 0,           // Xbox 360 controller
    17, 0x21, 0x00, 0x01, 0x01, 0x25, EP_IN, 20, 0, 0, 0, 0, 0x13, EP_OUT, 8, 0, 0,
    7, TUSB_DESC_ENDPOINT, EP_IN, TUSB_XFER_INTERRUPT, 32, 0, 1,    // collected every millisecond
    7, TUSB_DESC_ENDPOINT, EP_OUT, TUSB_XFER_INTERRUPT, 32, 0, 8,   // rumble and lights, not used
};
_Static_assert(sizeof configuration == 49, "the length is part of the configuration");

uint8_t const *tud_descriptor_device_cb(void) { return (uint8_t const *)&device; }
uint8_t const *tud_descriptor_configuration_cb(uint8_t i) { (void)i; return configuration; }

uint16_t const *tud_descriptor_string_cb(uint8_t number, uint16_t language) {
    (void)language;
    static const char *const text[] = {NULL, "Microsoft Corp.", "Controller", "1.00"};
    static uint16_t out[32];
    unsigned n = 0;
    if (number == 0) { out[1] = 0x0409; n = 1; }
    else if (number < 4) { for (const char *p = text[number]; *p && n < 31; p++) out[++n] = (uint8_t)*p; }
    else return NULL;
    out[0] = (uint16_t)(TUSB_DESC_STRING << 8 | (2 * n + 2));
    return out;
}

CFG_TUD_MEM_SECTION CFG_TUSB_MEM_ALIGN static uint8_t in_buf[32], out_buf[32], ctrl_buf[64];
static bool opened;

static void d_init(void) { opened = false; }
static bool d_deinit(void) { opened = false; return true; }
static void d_reset(uint8_t rh) { (void)rh; opened = false; }

static uint16_t d_open(uint8_t rh, tusb_desc_interface_t const *itf, uint16_t max) {
    if (itf->bInterfaceClass != 0xFF || itf->bInterfaceSubClass != 0x5D || itf->bInterfaceProtocol != 0x01) return 0;
    uint16_t used = 0;
    uint8_t const *d = (uint8_t const *)itf;
    uint8_t ep = 0;
    do {
        if (tu_desc_type(d) == TUSB_DESC_ENDPOINT) { TU_ASSERT(usbd_edpt_open(rh, (tusb_desc_endpoint_t const *)d), 0); ep++; }
        used = (uint16_t)(used + tu_desc_len(d));
        d = tu_desc_next(d);
    } while (used < max && ep < itf->bNumEndpoints);
    opened = true;
    usbd_edpt_xfer(rh, EP_OUT, out_buf, sizeof out_buf);
    return used;
}

static bool d_control(uint8_t rh, uint8_t stage, tusb_control_request_t const *r) { (void)rh; (void)stage; (void)r; return false; }

static bool d_xfer(uint8_t rh, uint8_t ep, xfer_result_t res, uint32_t n) {
    (void)res; (void)n;
    if (ep == EP_OUT) usbd_edpt_xfer(rh, EP_OUT, out_buf, sizeof out_buf); // read the rumble and forget it
    return true;
}

static usbd_class_driver_t const driver = {
    .name = "XBOX360", .init = d_init, .deinit = d_deinit, .reset = d_reset,
    .open = d_open, .control_xfer_cb = d_control, .xfer_cb = d_xfer, .sof = NULL,
};
usbd_class_driver_t const *usbd_app_driver_get_cb(uint8_t *count) { *count = 1; return &driver; }

bool tud_vendor_control_xfer_cb(uint8_t rh, uint8_t stage, tusb_control_request_t const *r) {
    if (r->bmRequestType == 0xC0 && r->bRequest == 0x42) {
        if (stage == CONTROL_STAGE_SETUP) {
            status_get((status_t *)ctrl_buf);
            return tud_control_xfer(rh, r, ctrl_buf, sizeof(status_t));
        }
        return true;
    }
    return false; // everything else is refused, as in GP2040-CE
}

bool xbox_send(const uint8_t report[20]) {
    if (!opened || !tud_ready() || usbd_edpt_busy(0, EP_IN)) return false;
    if (!usbd_edpt_claim(0, EP_IN)) return false;
    memcpy(in_buf, report, 20);
    if (usbd_edpt_xfer(0, EP_IN, in_buf, 20)) return true;
    usbd_edpt_release(0, EP_IN);
    return false;
}
