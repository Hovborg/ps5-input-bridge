// Messages between the Raspberry Pi and the Pico. Same format in both directions, and the same as in ../ps5_input_bridge/link.py.
//
//  0      A5                  start
//  1      type << 6 | number  type 1 = state, 2 = command, 3 = status from the Pico; the number counts 0-63
//  2-13   12 bytes            state:  buttons u16, LT u8, RT u8, LX, LY, RX, RY i16 (all little-endian)
//                             status: version u8, flags u8 (1 = receiving messages, 2 = the console collects reports),
//                                     safe_stops, bad, gaps, uart_errors, sent u16 (the lowest 16 bits)
//  14-15  CRC-16/CCITT        over bytes 1-13, little-endian
//
// The length is 16 on purpose: the Debug Probe passes on at most 16 bytes at a time.
#pragma once
#include <stdbool.h>
#include <stdint.h>

#define MESSAGE_LEN 16
#define PAYLOAD_LEN 12
#define MESSAGE_START 0xA5
#define MESSAGE_STATE 1
#define MESSAGE_COMMAND 2
#define MESSAGE_STATUS 3

typedef struct {
    uint8_t buf[MESSAGE_LEN];
    uint8_t filled;
    bool has_number;
    uint8_t last_number;
    uint32_t good; // messages with a correct CRC
    uint32_t bad;  // start byte found, but wrong CRC
    uint32_t gaps; // numbers missing from the sequence
} receiver_t;

typedef struct {
    uint8_t type;
    uint8_t number;
    uint8_t payload[PAYLOAD_LEN];
} message_t;

uint16_t crc16(const uint8_t *data, unsigned len);
void receiver_reset(receiver_t *r);
// Feed one byte at a time. True when a whole and correct message is in *out.
bool receiver_byte(receiver_t *r, uint8_t b, message_t *out);
void message_make(uint8_t out[MESSAGE_LEN], uint8_t type, uint8_t number, const uint8_t payload[PAYLOAD_LEN]);
// The report an Xbox 360 controller sends over USB: 20 bytes.
void xbox_report(const uint8_t payload[PAYLOAD_LEN], uint8_t out[20]);
