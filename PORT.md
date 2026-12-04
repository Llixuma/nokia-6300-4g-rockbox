# Port Overview

This port runs Rockbox natively inside the Nokia 6300 4G (`TA-1286`, Qualcomm `MSM8909`) without KaiOS. `./install_edl.sh` backs up stock KaiOS and replaces `/system` with a minimal native Rockbox image (`rootfs/rockbox_system.img`) containing only the Linux 4.9 display/audio kernel modules and required platform/QMI daemons.

## Storage & USB Layout

| Partition | Role under Rockbox | USB Exposure |
| :--- | :--- | :--- |
| `boot` | Stock kernel with adapted ramdisk (`rootfs/rockbox_boot.img`) | — |
| `system` | Minimal native `48 MiB` ext4 (`rootfs/rockbox_system.img`: `lcd.ko`, `audio_*.ko`, TZ/QMI daemons; KaiOS removed) | — |
| `cache` | FAT32 `RBROOT` containing `rockbox_root/.rockbox`, `Playlists`, `Recordings` | `lun.2` via `Settings -> System -> Expose Rockbox Root` |
| `userdata` | FAT32 `ROCKBOX` mounted at `/mnt/media_rw/internal` (`/Internal`) | `lun.1` (always attached) |
| MicroSD | Mounted at `/mnt/media_rw/sdcard` (`/microSD`) | `lun.0` (always attached) |
| `splash` | Optional `240x320` raw 16-bit boot logo (`rootfs/splash.img`) | — |
| `recovery`, `misc` | Untouched stock partitions | — |

At boot, `sbin/run_rockbox.sh` mounts `/cache` as FAT32, copies `rockbox.nokia6300` into RAM (`/data/rockbox.nokia6300`), runs from `/`, and writes logs to `/data/rockbox.log` while `sbin/usb_lun_watch.sh` re-attaches `lun.0`/`lun.1` on disconnect if ejected from a PC. Because `settings_menu.c` stops audio, closes file descriptors, and `exec`s `/sbin/usb_root_mode` (releasing `musl`-mapped codecs and `/cache` handles), `/sbin/expose_root.sh` unmounts `/cache` and its bind-mounts cleanly, exports `cache` over `lun.2`, waits until `RBROOT` is ejected and Back or OK is pressed, runs `/sbin/unexpose_root.sh`, and lets `init` restart Rockbox fresh.

To prevent the hardware watchdog from resetting the phone, stock platform services keep running while the KaiOS shell and boot-tamper checks are disabled in `rootfs/stock_rb_ramdisk/`. Android `/data` runs in RAM (`tmpfs`), freeing all of `userdata` for music.

## Hardware Architecture

- **Display (`lcd-nokia6300.c`)**: Maps `/dev/graphics/fb0` (`240x320` 16-bit color) and handles screen blanking on a background worker pinned to CPU `0` so sleep/wake never stalls audio
- **Audio (`nokia6300_codec.c`, `pcm-alsa.c`)**: Plays directly through ALSA `hw:0,0` at `48 kHz` with a dedicated high-priority playback thread pinned to CPU `3` (`16384`-frame buffer), keeping UI and decoding on CPUs `0-2`. Headphone output passes straight through; speaker output matches the volume slider cleanly, disables hardware boost, and applies `150 Hz` hardware plus `350 Hz` software high-pass protection
- **Clock (`rtc-nokia6300.c`, `run_rockbox.sh`)**: Stores time offsets relative to the kernel RTC in `.rockbox/rtc_offset` and restores wall-clock time at boot
- **Static `musl` Compatibility**: Builds the player as a non-PIE `musl` binary paired with PC-relative assembly fixes for `libmad` and `libffmpegFLAC`. Note that `mpegplayer.rock` still triggers `musl` text-relocation rejection if launched

## Development & Maintenance

### Live Updates over ADB

After changing Rockbox code, rebuild with `./build.sh` and push the updated binary over ADB without reflashing partitions:

```sh
adb push rockbox/build-nokia6300/rockbox.nokia6300 /cache/rockbox_root/.rockbox/rockbox.nokia6300
adb shell "stop rockbox && start rockbox"
```

Capture the screen (`240x320` raw RGB565):

```sh
adb shell "/sbin/fbgrab /data/fb.raw"
adb pull /data/fb.raw fb.raw
```

### Boot Splash Image

Generate a `240x320` 16-bit boot logo (center-cropped automatically from any input image):

```sh
python3 tools/src/logo_gen.py my_logo.png
```

This writes `rootfs/splash.img` automatically (same as `./build.sh --splash my_logo.png`), ready for `./install_edl.sh` or `edl w splash rootfs/splash.img`.

### Restoring Stock KaiOS

Using the backups saved by `./install_edl.sh` inside `backup/`, boot into EDL (`05c6:9008`) and flash the original partitions back (pass `--loader <path>` if `edl` needs a specific Firehose programmer):

```sh
edl w boot backup/boot.bin
edl w system backup/system.bin
edl w userdata backup/userdata.bin
edl w splash backup/splash.bin
edl w cache backup/cache.bin
edl reset
```

## Repository Contents

| Path | Purpose |
| :--- | :--- |
| `apply_patch.sh` | Clones upstream Rockbox (`2cd9df1d7d`) and applies the port patch |
| `build.sh` | Builds `rockbox.nokia6300`, `rockbox-full.zip`, and `rootfs/rockbox_cache.img` |
| `install_edl.sh` | Pulls `bkerler/edl` if needed, backs up stock partitions, builds native `boot`/`system`, flashes over EDL, and resets |
| `nokia6300-rockbox-upstream.patch` | Complete 31-file patch against upstream Rockbox |
| `rootfs/stock_rb_ramdisk/` | Adapted ramdisk, init scripts, `musl`/ALSA libraries, and `busybox` |
| `tools/src/` | `pack_bootimg.py`, `unpack_bootimg.py`, `make_native_system.py`, `make_fat32.py`, `logo_gen.py`, `cam_bridge.c`, `usb_root_mode.c`, `fbgrab.c`, `sendkey.c`, `edlreboot.c`, `hwprobe.c` |
| `tools/toolchain/` | Bundled `arm-linux-musleabihf-gcc` cross-compiler (`11.2.1`) |
| `tools/sysroot/` | Bundled Alpine ARMv7 ALSA (`usr/include/alsa/asoundlib.h`) and `musl` sysroot |
| `LICENSE` | GNU General Public License v3.0 |
