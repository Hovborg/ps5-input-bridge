# How the delay was measured

Measured in December 2026 with the original version of this code.

## From a command to the picture

A PC sent commands over an open SSH connection to the Pi and read the PS5's picture from an HDMI capture device (RØDE Streamer X). One clock on
the PC was read right before the command was written and again when a new picture arrived. The numbers therefore include the network, the Pi, the
Pico, the adapter, the game, drawing the picture and the way back through the capture device.

| Input | Tries | Median | Range |
|---|---|---|---|
| Right stick, 80 % for 170 ms, on foot: first picture where the scene has moved at least 1.5 pixels sideways | 12 | 226 ms | 176-281 ms |
| Changing tabs in the pause menu: first picture with the change | 14 | 353 ms | 310-377 ms |

Use each number for the kind of action it describes. A car or an animation in the game has its own delay on top.

## On the Pi

From a command to the bridge's answer, sent after the state was written to the serial port: median 1.55 ms, 1.09-7.40 ms, 50 tries. It does not
prove that the console received anything.

## The wire and the Pico

The Pico was plugged into a Mac instead of the adapter and read through macOS' own controller driver. The tools are in [`lab/`](../lab/README.md).

| Test | Result |
|---|---|
| Every button, analog triggers and both sticks | 82 of 82 steps right |
| 1000 messages a second | 9002 followed, 0 errors |
| The sender is killed | everything released after 99-100 ms |
| From the Pi to USB on the Mac | median 1.2 ms, 95 % within 1.9 ms. The two clocks were compared with up to 1.7 ms of uncertainty |

## Not measured

From a finger on a DualSense to the TV, and what the adapter adds by itself.
