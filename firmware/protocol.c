#include "protocol.h"
#include <string.h>

uint16_t crc16(const uint8_t *data, unsigned len) {
    uint16_t crc = 0xFFFF;
    while (len--) {
        crc ^= (uint16_t)(*data++) << 8;
        for (int i = 0; i < 8; i++) crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
    }
    return crc;
}

void receiver_reset(receiver_t *r) { memset(r, 0, sizeof *r); }

// Drop the first byte and move on to the next possible start.
static void skip_ahead(receiver_t *r) {
    unsigned i = 1;
    while (i < r->filled && r->buf[i] != MESSAGE_START) i++;
    r->filled -= (uint8_t)i;
    memmove(r->buf, r->buf + i, r->filled);
}

bool receiver_byte(receiver_t *r, uint8_t b, message_t *out) {
    r->buf[r->filled++] = b;
    while (r->filled) {
        if (r->buf[0] != MESSAGE_START) { skip_ahead(r); continue; }
        if (r->filled < MESSAGE_LEN) return false;
        uint16_t crc = (uint16_t)(r->buf[14] | (r->buf[15] << 8));
        if (crc16(r->buf + 1, MESSAGE_LEN - 3) != crc) { r->bad++; skip_ahead(r); continue; }
        out->type = r->buf[1] >> 6;
        out->number = r->buf[1] & 63;
        memcpy(out->payload, r->buf + 2, PAYLOAD_LEN);
        r->filled = 0;
        r->good++;
        if (r->has_number) r->gaps += (out->number - r->last_number - 1) & 63;
        r->has_number = true;
        r->last_number = out->number;
        return true;
    }
    return false;
}

void message_make(uint8_t out[MESSAGE_LEN], uint8_t type, uint8_t number, const uint8_t payload[PAYLOAD_LEN]) {
    out[0] = MESSAGE_START;
    out[1] = (uint8_t)(type << 6 | (number & 63));
    memcpy(out + 2, payload, PAYLOAD_LEN);
    uint16_t c = crc16(out + 1, MESSAGE_LEN - 3);
    out[14] = (uint8_t)c;
    out[15] = (uint8_t)(c >> 8);
}

void xbox_report(const uint8_t payload[PAYLOAD_LEN], uint8_t out[20]) {
    memset(out, 0, 20);
    out[1] = 20;
    memcpy(out + 2, payload, PAYLOAD_LEN);
    out[3] &= 0xF7; // the controller has no bit 11
}
