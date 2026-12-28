# PS5 Input Bridge på dansk

**Styr en PS5 fra en Raspberry Pi. Mennesker og programmer deler én PlayStation 5-controller på samme tid.**

To DualSense over Bluetooth og ét program styrer den samme spiller. Alt samles på en Raspberry Pi 5 og når konsollen som én almindelig
kablet controller. Ingen af dem kan stoppe de andre, og Remote Play bruges ikke.

`DualSense og programmer → Raspberry Pi 5 → Debug Probe → Pico 2 W → Brook Wingman P5 → PS5`

## Kom i gang

1. **Ledninger:** Debug Probes port **U**: orange til Picos ben 7, sort til ben 8. Gul til ben 6 er valgfri.
2. **Pico:** Hold BOOTSEL nede, mens den sættes i en computer. Kopiér `ps5-input-bridge.uf2` over på drevet. Sæt derefter Pico i Wingman P5.
3. **PS5:** Indstillinger → Tilbehør → Controller → Kommunikationsmetode → **Brug USB-kabel**.
4. **Pi:** `git clone https://github.com/Hovborg/ps5-input-bridge.git && cd ps5-input-bridge && ./install.sh`
5. **DualSense:** Par den med Pi'en i `bluetoothctl`. Hold Create og PS nede, til lyset blinker hurtigt.
6. **Kontrol:** `ps5-input-bridge status` skal slutte med `Ready: yes`.

Prøv `ps5-input-bridge send "tap down"`. Den [engelske vejledning](README.md) er den fulde: dele, kommandoer, knapper, indstillinger, fejlfinding,
målinger og begrænsninger.

Licensen er [MIT](LICENSE). Andres arbejde står i [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
