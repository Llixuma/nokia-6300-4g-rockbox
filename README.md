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
2. Build Rockbox and the FAT32 root image (`rootfs/rockbox_cache.img`), optionally adding a custom boot logo (center-cropped to `240x320` as `rootfs/splash.img`):
   ```sh
   ./build.sh --splash my_logo.png
   ```
   Omit `--splash my_logo.png` to keep the stock boot logo.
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

## Script Options

| Script | Option | Effect |
| :--- | :--- | :--- |
| `./build.sh` | `--overlay <dir>` | Copy extra files from `<dir>` into `rootfs/rockbox_cache.img` |
| `./build.sh` | `--splash <image>` | Center-crop `<image>` to `240x320` `RGB565` as `rootfs/splash.img` |
| `./install_edl.sh` | `--skip-userdata-backup` | Skip reading stock `userdata` into `backup/userdata.bin` |
| `./install_edl.sh` | `--boot-only` | Repack and flash only `rootfs/rockbox_boot.img`, then reset |
| `./apply_patch.sh` | `[target_dir]` | Clone/apply `nokia6300-rockbox-upstream.patch` into `target_dir` (default: `rockbox`) |

## More Details

See [PORT.md](PORT.md) for partition layout, audio pipeline details, live ADB updates, custom boot logos, and stock KaiOS restoration.

## Boot Process

```mermaid
flowchart TD
    subgraph HW["1. Hardware & Qualcomm Bootloader"]
        PWR["Power On (MSM8909)"] --> PBL["PBL / SBL1"]
        PBL --> LK["Qualcomm LK (aboot)"]
        LK --> SPLASH["Display splash.img (240x320 RGB565)"]
        LK --> BOOTIMG["Load rockbox_boot.img (boot partition)"]
    end

    subgraph KERNEL["2. Linux Kernel"]
        BOOTIMG --> K["Stock Linux Kernel"]
        K --> KINIT["Init hardware: fb0, backlight, ALSA card0, eMMC, MicroSD, USB gadget"]
        KINIT --> RAMDISK["Unpack stock_rb_ramdisk.cpio.gz -> exec /init"]
    end

    subgraph INIT["3. Android init & RC Scripts"]
        RAMDISK --> INITBIN["/init (loads default.prop & init.rc)"]
        INITBIN --> UEVENT["ueventd (ueventd.rc, ueventd.qcom.rc: /dev/snd, fb0, input)"]
        INITBIN --> QCOM["init.qcom.rc"]
        QCOM --> QUSB["init.qcom.usb.rc (creates mass_storage.0 lun.1 & lun.2)"]
        QCOM --> TARGET["init.target.rc"]
        TARGET --> EMMC["init.emmc.true.rc (tmpfs /data, skips /cache)"]
        TARGET --> PROJ["init.project.rc -> init.project.leo.rc"]
        EMMC --> FSTAB["fstab.qcom (mounts /system, skips userdata)"]
        INITBIN --> B2G["init.b2g.rc (disables KaiOS, sets USB mass_storage,adb 05c6:9015)"]
        B2G --> ADBD["Start adbd"]
        B2G --> RBSVC["Start rockbox service (/sbin/run_rockbox.sh)"]
    end

    subgraph LAUNCH["4. Rockbox Launcher (/sbin/run_rockbox.sh)"]
        RBSVC --> WAIT["Wait for /proc/asound/card0, /dev/snd/pcmC0D0p, & cache block dev"]
        WAIT --> MCACHE["Mount cache (vfat) -> /cache (RBROOT)"]
        MCACHE --> MUSER["Mount userdata (vfat, auto-mkfs.vfat ROCKBOX if stock) -> /mnt/media_rw/internal"]
        MUSER --> MSD["Mount MicroSD (mmcblk1p1) -> /mnt/media_rw/sdcard"]
        MSD --> BIND["Bind-mount Internal & microSD into /cache/rockbox_root/"]
        BIND --> USBLUN["Attach MicroSD -> USB lun.0 & userdata -> USB lun.1"]
        USBLUN --> RTC["Restore clock from rtc_offset + rtc0/since_epoch"]
        RTC --> STAGE["Copy rockbox.nokia6300 -> /data/, backlight=160, fb0 unblank, sys.boot_completed=1"]
        STAGE --> EXEC["exec /data/rockbox.nokia6300 (log -> /data/rockbox.log)"]
    end

    subgraph RUNTIME["5. Rockbox Runtime"]
        EXEC --> RB["Rockbox (UI on CPUs 0-2, fb_blank_worker on CPU 0, 48 kHz ALSA on CPU 3 SCHED_FIFO)"]
        RB -. "Expose Rockbox Root" .-> EXP["/sbin/expose_root.sh (umount /cache -> USB lun.2)"]
        EXP -. "Eject & resume" .-> UNEXP["/sbin/unexpose_root.sh (clear lun.2 -> remount /cache & binds)"]
        UNEXP -.-> RB
    end
```
