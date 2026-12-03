# Rockbox for Nokia 6300 4G

Native Rockbox port for the Nokia 6300 4G (`TA-1286`), booting straight into Rockbox over the stock kernel and hardware audio drivers while removing KaiOS from `/system` and turning internal `userdata` into a USB-accessible FAT32 music drive.

## Disclaimer: made entirely by gemini carbon and neon.
This is honestly just a shitpost, but its a working shitpost, so enjoy.

## What Works

- **Display and Splash**: Hardware `240x320` screen with async screen blanking and optional custom `RGB565` boot logo
- **Audio**: Dedicated `48 kHz` playback thread pinned to CPU `3`, untweaked headphone output, and speaker-only `150 Hz` / `350 Hz` protection filtering
- **Controls**: Directional D-pad, center `OK` play/select, top-left/top-right and `*`/`#` volume keys, headphone jack detection, battery gauge, and persistent clock
- **Storage over USB**: Automatic MicroSD (`microSD`), `2.39 GiB` internal FAT32 music storage (`Internal`), and on-demand Rockbox root sharing (`Settings -> System -> Expose Rockbox Root`)

## Install (4 Steps, EDL)

### Prerequisites

- Linux with `python3`, `git`, `make`, `curl`, `tar`, and `gcc`/`g++` installed.
- `./build.sh` downloads the `arm-linux-musleabihf` toolchain (`tools/toolchain`) and Alpine ARMv7 ALSA sysroot (`tools/sysroot`) automatically if missing (or override with `NOKIA6300_SDK_PATH` and `NOKIA6300_SYSROOT_PATH`).
- `./install_edl.sh` clones `bkerler/edl` with its `Loaders` submodule into `tools/edl`.

### Steps

1. Clone this repository:
   ```sh
   git clone <your-repo-url> nokia6300-rockbox
   cd nokia6300-rockbox
   ```
2. Build Rockbox and the FAT32 root image (`rootfs/rockbox_cache.img`):
   ```sh
   ./build.sh
   ```
3. Put the phone into Qualcomm EDL mode (`05c6:9008`) and connect it over USB. (On an existing install with ADB enabled, run `adb shell /sbin/edlreboot`.)
4. Run the EDL installer:
   ```sh
   ./install_edl.sh
   ```
   The installer backs up stock `boot`, `cache`, `splash`, `system`, and `userdata` to `backup/`, builds `rootfs/rockbox_boot.img` and a minimal native `rootfs/rockbox_system.img` (without KaiOS), flashes `boot`, `system`, and `cache` (plus `rootfs/splash.img` if present), and reboots into Rockbox. On first boot, untouched stock `userdata` is formatted as FAT32 (`ROCKBOX`) automatically.

## Controls & USB Drives

| Key | In Menus / Lists | While Playing (WPS) |
| :--- | :--- | :--- |
| D-pad Up / Down | Move up / down | Playlist (Down), Pitch screen (hold Up) |
| D-pad Left / Right | Back / open | Previous / next track (hold to seek) |
| Center (`OK`) | Select (hold: context menu) | Play / pause (hold: stop) |
| Top-left / `*` | Volume down | Volume down |
| Top-right / `#` | Volume up | Volume up |
| Call button | QuickScreen / go to WPS | Play / pause (hold: hotkey) |
| Back / End (hold) | Back (hold: main menu) | Browse files (hold: main menu) |
| Power button | Lock / unlock keys (hold: power off) | Lock / unlock keys (hold: power off) |

Connecting the phone to a PC exposes **MicroSD** and **Internal** (`ROCKBOX`) as USB drives plus root ADB. To edit Rockbox themes, plugins, fonts, or `config.cfg` over USB, open **Settings -> System -> Expose Rockbox Root** to mount `RBROOT` on your PC, safely eject `RBROOT` when done, and press Back or OK on the phone to resume Rockbox.

## More Details

See [PORT.md](PORT.md) for partition layout, audio pipeline details, live ADB updates, custom boot logos, and stock KaiOS restoration.
