// Pico 2 W between the Raspberry Pi 5 (Debug Probe, UART) and the Brook Wingman P5 (USB).
// Receives the state of the controller on GP5 and shows it as an Xbox 360 controller. Ten times a second it reports on GP4
// whether the messages get through. That wire is optional.
#include <string.h>
#include "hardware/gpio.h"
#include "hardware/uart.h"
#include "hardware/watchdog.h"
#include "pico/bootrom.h"
#include "pico/time.h"
#include "protocol.h"
#include "tusb.h"
#include "usb_xbox.h"

#define WIRE uart1
#define WIRE_RX 5             // pin 7, from the probe's TX (orange)
#define WIRE_TX 4             // pin 6, to the probe's RX (yellow)
#define STATUS_US 100000
#define WIRE_BAUD 2000000
#define SAFE_STOP_US 100000   // let go of everything when no good message has arrived for 0.1 s
#define WATCHDOG_MS 1000      // restart if the program hangs

static const uint8_t released[PAYLOAD_LEN];
static const uint8_t bootloader[PAYLOAD_LEN] = {'E', 'N', 'T', 'E', 'R', 'B', 'O', 'O', 'T', 'S', 'E', 'L'};

static receiver_t receiver;
static uint8_t wanted[PAYLOAD_LEN], sent[PAYLOAD_LEN];
static bool active, must_send = true;
static uint32_t last_good_us, uart_errors, sent_count;
static uint16_t safe_stops;
static uint32_t waiting_since_us; // a report has been waiting to be collected since then
static bool waiting;

void status_get(status_t *s) {
    *s = (status_t){.version = 3, .active = active, .safe_stops = safe_stops, .good = receiver.good, .bad = receiver.bad,
                    .gaps = receiver.gaps, .uart_errors = uart_errors, .sent = sent_count, .uptime_ms = to_ms_since_boot(get_absolute_time())};
}

// New connection to the computer or adapter: send the current state again.
void tud_mount_cb(void) { must_send = true; }
void tud_resume_cb(void) { must_send = true; }

static void read_wire(void) {
    message_t m;
    while (uart_is_readable(WIRE)) {
        uint32_t dr = uart_get_hw(WIRE)->dr;
        if (dr & 0xF00) { uart_errors++; if (dr & 0x700) continue; } // 0x800 = an earlier byte was lost, but this one is good
        if (!receiver_byte(&receiver, (uint8_t)dr, &m)) continue;
        if (m.type == MESSAGE_STATE) {
            memcpy(wanted, m.payload, PAYLOAD_LEN);
            last_good_us = time_us_32();
            active = true;
        } else if (m.type == MESSAGE_COMMAND && !memcmp(m.payload, bootloader, PAYLOAD_LEN)) {
            rom_reset_usb_boot(0, 0); // ready for new firmware without touching the button
        }
    }
}

// Never writes while anything is queued, so the controls can never end up waiting for this wire.
static void report_status(void) {
    static uint32_t last;
    static uint8_t number;
    uint32_t now = time_us_32();
    if (now - last < STATUS_US || !(uart_get_hw(WIRE)->fr & UART_UARTFR_TXFE_BITS)) return;
    last = now;
    bool collected = tud_ready() && !(waiting && now - waiting_since_us > STATUS_US);
    const uint16_t counts[5] = {safe_stops, (uint16_t)receiver.bad, (uint16_t)receiver.gaps, (uint16_t)uart_errors, (uint16_t)sent_count};
    uint8_t payload[PAYLOAD_LEN] = {3, (uint8_t)(active | collected << 1)}, b[MESSAGE_LEN];
    memcpy(payload + 2, counts, sizeof counts);
    message_make(b, MESSAGE_STATUS, number++, payload);
    for (int i = 0; i < MESSAGE_LEN; i++) uart_get_hw(WIRE)->dr = b[i]; // the queue is empty and holds 32
}

int main(void) {
    uart_init(WIRE, WIRE_BAUD);
    uart_set_fifo_enabled(WIRE, true);
    gpio_set_function(WIRE_RX, GPIO_FUNC_UART);
    gpio_set_function(WIRE_TX, GPIO_FUNC_UART);
    gpio_pull_up(WIRE_RX);    // a loose wire must not look like data
    tusb_init();
    watchdog_enable(WATCHDOG_MS, true);
    while (true) {
        watchdog_update();
        read_wire();
        if (active && time_us_32() - last_good_us > SAFE_STOP_US) {
            active = false;
            receiver.has_number = false; // a new sender starts its numbers over
            if (memcmp(wanted, released, PAYLOAD_LEN)) safe_stops++;
            memcpy(wanted, released, PAYLOAD_LEN);
        }
        if (must_send || memcmp(wanted, sent, PAYLOAD_LEN)) {
            uint8_t r[20];
            xbox_report(wanted, r);
            if (xbox_send(r)) { memcpy(sent, wanted, PAYLOAD_LEN); must_send = false; sent_count++; waiting = false; }
            else if (!waiting) { waiting = true; waiting_since_us = time_us_32(); }
        } else waiting = false; // went back before it was collected: nothing to wait for
        report_status();
        tud_task();
    }
}
