# Third-party notices

PS5 Input Bridge itself is under the [MIT license](LICENSE). It builds on the work below. Keep this file together with the source code and with
every `ps5-input-bridge.uf2` you pass on, because that file contains parts of the projects marked "in the firmware".

| Project | Used for | License | In the firmware |
|---|---|---|---|
| [Stadia_Pico_PS5](https://github.com/BjornBrorsson/Stadia_Pico_PS5) by Björn Brorsson | `firmware/usb_xbox.c` follows its USB descriptors for the Brook Wingman P5 | MIT | yes |
| [Raspberry Pi Pico SDK](https://github.com/raspberrypi/pico-sdk) 2.3.1 | building the firmware | BSD-3-Clause | yes |
| [TinyUSB](https://github.com/hathach/tinyusb) (comes with the SDK) | USB on the Pico | MIT | yes |
| [printf](https://github.com/mpaland/printf) by Marco Paland (comes with the SDK) | the SDK's messages | MIT | yes |
| [newlib](https://sourceware.org/newlib/COPYING.NEWLIB) and libgcc from the Arm GNU Toolchain | the C runtime | permissive, and GPLv3 with the GCC Runtime Library Exception | yes |
| [GP2040-CE](https://github.com/OpenStickCommunity/GP2040-CE) | read to learn how an Xbox 360 controller answers requests; no code copied | MIT | no |
| [python-evdev](https://github.com/gvalkov/python-evdev) | reading controllers and making the virtual one; installed separately | BSD-3-Clause | no |
| [pySerial](https://github.com/pyserial/pyserial) | the serial port; installed separately | BSD-3-Clause | no |
| [PyUSB](https://github.com/pyusb/pyusb) | only `lab/pico_reader_macos.py`; installed separately | BSD-3-Clause | no |

## Stadia_Pico_PS5

```text
MIT License

Copyright (c) 2026 Björn Brorsson

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Raspberry Pi Pico SDK

```text
Copyright 2020 (c) 2020 Raspberry Pi (Trading) Ltd.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the
following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following
   disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following
   disclaimer in the documentation and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its contributors may be used to endorse or promote products
   derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES,
INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY,
WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF
THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## TinyUSB

```text
The MIT License (MIT)

Copyright (c) 2018, hathach (tinyusb.org)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
```

## printf

```text
The MIT License (MIT)

Copyright (c) 2014-2019 Marco Paland, PALANDesign Hannover, Germany

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Trademarks

PlayStation, PS5 and DualSense belong to Sony Interactive Entertainment. Xbox and Xbox 360 belong to Microsoft. Raspberry Pi belongs to
Raspberry Pi Ltd. Brook and Wingman belong to Brook Gaming. PS5 Input Bridge is not made, approved or supported by any of them. The names are only
used to say what it works with. The firmware reports the USB identity of a wired Xbox 360 controller because that is what the adapter
understands.
