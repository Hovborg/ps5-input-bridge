# Protocol

## Pi and Pico

A serial line at 2 Mbit/s, 8N1, through the Debug Probe. Every message is 16 bytes, the same in both directions. The Debug Probe passes on at
most 16 bytes at a time, so a longer message would be split.

| Byte | Content |
|---|---|
| 0 | `A5` |
| 1 | type × 64 + number. The number counts 0-63 and shows lost messages |
| 2-13 | payload, 12 bytes |
| 14-15 | CRC-16/CCITT-FALSE over bytes 1-13, low byte first |

**Type 1, state (Pi → Pico).** All numbers are little-endian, as in Python's `struct.pack("<HBBhhhh", …)`: buttons, LT, RT, LX, LY, RX, RY.
Up is positive on the sticks. The button bits are those of the Xbox 360 controller:

| Bit | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| | up | down | left | right | Start | Back | LSB | RSB | LB | RB | Xbox | A | B | X | Y |

The state is repeated every 5 ms, also when nothing changes. When the Pico has not received a good message for 100 ms it releases everything.

**Type 2, command (Pi → Pico).** The payload `ENTERBOOTSEL` restarts the Pico as a USB drive for new firmware. All others are ignored.

**Type 3, status (Pico → Pi), ten times a second.** `struct.unpack("<BB5H", …)`: firmware version, flags (1 = messages arrive, 2 = the reports are
collected over USB), safe stops, bad messages, gaps, serial errors, reports sent. The five counters are the lowest 16 bits. It needs the yellow
wire. Without it everything else works the same.

Known message, used by the tests on both sides: number 7, cross and up held, L2 = 200, R2 = 100, LX = -32768, LY = 32767, RX = 513, RY = 1027:

```
a5 47 01 10 c8 64 00 80 ff 7f 01 02 03 04 09 dc
```

## The direct channel

`$XDG_RUNTIME_DIR/ps5-input-bridge-direct.sock` is a Unix socket of type `SOCK_SEQPACKET`. `ps5-input-bridge send --direct` uses it, and so can your own
program if it wants to send whole states and skip the command language.

1. Take the file lock `$XDG_RUNTIME_DIR/ps5-input-bridge.lock` with `flock`, so two programs do not fight over the channel.
2. Connect. The bridge sends `ok`. If the connection closes without it, another program has the channel.
3. Send the 12-byte payload of a type 1 message. Remember that Create is Back + Start and the touchpad click is Back.
4. Read the answer before you send the next one: `ok`, `menu` or `offline`.
5. Send again within 150 ms, also when nothing changes, or your buttons are released.

## The virtual controller

`ps5-input-bridge-pad.sock` (programs) and `ps5-input-bridge-remote.sock` (a person on another screen) are ordinary stream sockets: one line of UTF-8 text in,
one line out. The language is in the [README](../README.md#commands). Several programs may be connected at the same time; their lines are carried
out one after the other.

`ps5-input-bridge-ready` in the same folder exists only while the bridge reaches the Pico.
