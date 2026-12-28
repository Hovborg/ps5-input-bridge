// The Pico shows up as a wired Xbox 360 controller.
#pragma once
#include <stdbool.h>
#include <stdint.h>

// Numbers for troubleshooting. Read over USB with request C0 / 42 (see ../lab/pico_reader_macos.py). All little-endian.
typedef struct __attribute__((packed)) {
    uint8_t version;
    uint8_t active;       // 1 while messages arrive from the Raspberry Pi
    uint16_t safe_stops;  // times something was held and got released because the messages stopped
    uint32_t good;
    uint32_t bad;
    uint32_t gaps;
    uint32_t uart_errors; // lost or damaged bytes on the wire
    uint32_t sent;        // reports sent over USB
    uint32_t uptime_ms;
} status_t;

// Send the report if the previous one has been collected. True when it is queued.
bool xbox_send(const uint8_t report[20]);
// Called when the computer or adapter asks for the status.
void status_get(status_t *s);
