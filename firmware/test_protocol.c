// Runs on the computer: cc -Wall -Wextra -o t test_protocol.c protocol.c && ./t
#include "protocol.h"
#include <stdio.h>
#include <string.h>

static int failures;
#define CHECK(x) do { if (!(x)) { printf("FAILED line %d: %s\n", __LINE__, #x); failures++; } } while (0)

static void make(uint8_t *b, uint8_t type, uint8_t number, const uint8_t *payload) {
    b[0] = 0xA5; b[1] = (uint8_t)(type << 6 | (number & 63)); memcpy(b + 2, payload, 12);
    uint16_t c = crc16(b + 1, 13); b[14] = (uint8_t)c; b[15] = (uint8_t)(c >> 8);
}
static int feed(receiver_t *r, const uint8_t *b, unsigned n, message_t *out) {
    int count = 0; for (unsigned i = 0; i < n; i++) count += receiver_byte(r, b[i], out); return count;
}

int main(void) {
    CHECK(crc16((const uint8_t *)"123456789", 9) == 0x29B1); // the known check value for CRC-16/CCITT-FALSE
    receiver_t r; message_t m; uint8_t b[MESSAGE_LEN], p[12] = {1, 0x18, 200, 100, 0, 0x80, 0xFF, 0x7F, 1, 2, 3, 4};
    receiver_reset(&r); make(b, 1, 7, p);
    CHECK(feed(&r, b, 16, &m) == 1 && m.type == 1 && m.number == 7 && !memcmp(m.payload, p, 12));

    // noise in front, including a false start
    uint8_t noise[] = {0, 0xA5, 0xA5, 0x5A, 9, 0xA5};
    CHECK(feed(&r, noise, sizeof noise, &m) == 0);
    make(b, 1, 8, p); int n = feed(&r, b, 16, &m); make(b, 1, 9, p); n += feed(&r, b, 16, &m);
    CHECK(n == 2 && m.number == 9);

    // every single flipped bit must be rejected, and the next message must get through
    for (int bit = 0; bit < 16 * 8; bit++) {
        receiver_reset(&r); make(b, 1, 1, p); b[bit / 8] ^= (uint8_t)(1 << (bit % 8));
        CHECK(feed(&r, b, 16, &m) == 0);
        int g = 0; for (int k = 2; k < 5; k++) { make(b, 1, (uint8_t)k, p); g += feed(&r, b, 16, &m); }
        CHECK(g >= 2 && m.number == 4);
    }
    // the start byte in the middle of the payload
    uint8_t p2[12] = {0xA5, 0x5A, 0xA5, 0x5A, 0xA5, 0x5A, 0xA5, 0x5A, 0xA5, 0x5A, 0xA5, 0x5A};
    receiver_reset(&r); n = 0; for (int k = 0; k < 300; k++) { make(b, 1, (uint8_t)k, p2); n += feed(&r, b, 16, &m); }
    CHECK(n == 300 && r.gaps == 0 && r.bad == 0);
    // missing messages are counted
    receiver_reset(&r); make(b, 1, 62, p); feed(&r, b, 16, &m); make(b, 1, 1, p); feed(&r, b, 16, &m); CHECK(r.gaps == 2);

    // the same bytes as in ../tests/test_link.py
    const uint8_t known[16] = {0xA5, 0x47, 0x01, 0x10, 0xC8, 0x64, 0x00, 0x80, 0xFF, 0x7F, 0x01, 0x02, 0x03, 0x04, 0x09, 0xDC};
    receiver_reset(&r); CHECK(feed(&r, known, 16, &m) == 1 && m.type == 1 && m.number == 7 && m.payload[2] == 200);

    // status from the Pico
    const uint8_t st[12] = {3, 3, 1, 0, 2, 0, 3, 0, 4, 0, 5, 0}; uint8_t a[16], c[16]; message_make(a, MESSAGE_STATUS, 5, st); make(c, 3, 5, st);
    CHECK(!memcmp(a, c, 16) && a[1] == 0xC5);

    uint8_t x[20]; xbox_report(p, x);
    CHECK(x[0] == 0 && x[1] == 20 && x[2] == 1 && x[3] == 0x10 && x[4] == 200 && x[5] == 100 && x[6] == 0 && x[7] == 0x80 && x[8] == 0xFF && x[9] == 0x7F && x[13] == 4 && x[19] == 0);
    if (failures) printf("%d failures\n", failures); else puts("protocol: all good");
    return failures != 0;
}
