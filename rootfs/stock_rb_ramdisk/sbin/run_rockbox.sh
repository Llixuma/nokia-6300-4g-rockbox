#!/bin/sh
i=0
while [ $i -lt 200 ]; do
    if [ -b /dev/block/bootdevice/by-name/cache ] && ! /sbin/busybox grep -q " /cache " /proc/mounts; then
        /sbin/busybox mount -t vfat -o utf8,umask=000 /dev/block/bootdevice/by-name/cache /cache 2>/dev/null
    fi
    if [ -e /proc/asound/card0 ] && [ -e /dev/snd/pcmC0D0p ] && [ -f /cache/rockbox_root/.rockbox/rockbox.nokia6300 ]; then
        break
    fi
    /sbin/busybox usleep 100000
    i=$((i + 1))
done
if ! /sbin/busybox grep -q " /cache " /proc/mounts; then
    [ -b /dev/block/bootdevice/by-name/cache ] && /sbin/busybox mount -t vfat -o utf8,umask=000 /dev/block/bootdevice/by-name/cache /cache 2>/dev/null
fi
[ -L /cache/rockbox_root/microSD ] && /sbin/busybox rm -f /cache/rockbox_root/microSD
[ -L /cache/rockbox_root/Internal ] && /sbin/busybox rm -f /cache/rockbox_root/Internal
/sbin/busybox mkdir -p /cache/rockbox_root/Playlists /cache/rockbox_root/Recordings /cache/rockbox_root/microSD /cache/rockbox_root/Internal /mnt/media_rw/sdcard /mnt/media_rw/internal
if [ -b /dev/block/bootdevice/by-name/userdata ] && ! /sbin/busybox grep -q " /mnt/media_rw/internal " /proc/mounts; then
    if ! /sbin/busybox mount -t vfat -o utf8,umask=000 /dev/block/bootdevice/by-name/userdata /mnt/media_rw/internal 2>/dev/null; then
        UTYPE=$(/sbin/busybox blkid /dev/block/bootdevice/by-name/userdata 2>/dev/null)
        case "$UTYPE" in
            *vfat*) ;;
            *)
                /sbin/busybox mkfs.vfat -n ROCKBOX /dev/block/bootdevice/by-name/userdata >/dev/null 2>&1
                /sbin/busybox mount -t vfat -o utf8,umask=000 /dev/block/bootdevice/by-name/userdata /mnt/media_rw/internal 2>/dev/null
                ;;
        esac
    fi
fi
if [ -b /dev/block/bootdevice/by-name/userdata ] && [ -e /config/usb_gadget/g1/functions/mass_storage.0/lun.1/file ]; then
    CUR_LUN1=$(/sbin/busybox cat /config/usb_gadget/g1/functions/mass_storage.0/lun.1/file 2>/dev/null)
    if [ "$CUR_LUN1" != "/dev/block/bootdevice/by-name/userdata" ]; then
        echo 1 > /config/usb_gadget/g1/functions/mass_storage.0/lun.1/removable 2>/dev/null
        echo /dev/block/bootdevice/by-name/userdata > /config/usb_gadget/g1/functions/mass_storage.0/lun.1/file 2>/dev/null
    fi
fi
/sbin/busybox nohup /sbin/usb_lun_watch.sh </dev/null >/dev/null 2>&1 &
if ! /sbin/busybox grep -q " /mnt/media_rw/sdcard " /proc/mounts; then
    if [ -b /dev/block/mmcblk1p1 ]; then
        /sbin/busybox mount -t vfat -o utf8,umask=000 /dev/block/mmcblk1p1 /mnt/media_rw/sdcard 2>/dev/null
    elif [ -b /dev/block/mmcblk1 ]; then
        /sbin/busybox mount -t vfat -o utf8,umask=000 /dev/block/mmcblk1 /mnt/media_rw/sdcard 2>/dev/null
    fi
fi
if [ -b /dev/block/mmcblk1 ] && [ -e /config/usb_gadget/g1/functions/mass_storage.0/lun.0/file ]; then
    CUR_LUN=$(/sbin/busybox cat /config/usb_gadget/g1/functions/mass_storage.0/lun.0/file 2>/dev/null)
    if [ "$CUR_LUN" != "/dev/block/mmcblk1" ]; then
        echo 1 > /config/usb_gadget/g1/functions/mass_storage.0/lun.0/removable 2>/dev/null
        echo /dev/block/mmcblk1 > /config/usb_gadget/g1/functions/mass_storage.0/lun.0/file 2>/dev/null
    fi
fi
if /sbin/busybox grep -q " /mnt/media_rw/sdcard " /proc/mounts && ! /sbin/busybox grep -q " /cache/rockbox_root/microSD " /proc/mounts; then
    /sbin/busybox mount --bind /mnt/media_rw/sdcard /cache/rockbox_root/microSD 2>/dev/null
fi
if /sbin/busybox grep -q " /mnt/media_rw/internal " /proc/mounts && ! /sbin/busybox grep -q " /cache/rockbox_root/Internal " /proc/mounts; then
    /sbin/busybox mount --bind /mnt/media_rw/internal /cache/rockbox_root/Internal 2>/dev/null
fi
if [ -r /cache/rockbox_root/.rockbox/rtc_offset ] && [ -r /sys/class/rtc/rtc0/since_epoch ]; then
    read RTC_OFF < /cache/rockbox_root/.rockbox/rtc_offset
    read RTC_EPOCH < /sys/class/rtc/rtc0/since_epoch
    if [ -n "$RTC_OFF" ] && [ -n "$RTC_EPOCH" ]; then
        NOW=$((RTC_OFF + RTC_EPOCH))
        if [ "$NOW" -gt 1577836800 ]; then
            /sbin/busybox date -s "@$NOW" >/dev/null 2>&1
        fi
    fi
fi
/sbin/busybox cp -f /cache/rockbox_root/.rockbox/rockbox.nokia6300 /data/rockbox.nokia6300
/sbin/busybox chmod 0755 /data/rockbox.nokia6300
echo 160 > /sys/class/leds/lcd-backlight/brightness
echo 0 > /sys/class/graphics/fb0/blank 2>/dev/null
export HOME=/cache/rockbox_root
export RBROOT=/cache/rockbox_root
export ALSA_CONFIG_PATH=/usr/share/alsa/alsa.conf
export PATH=/sbin:/usr/bin:/system/bin
/system/bin/setprop sys.boot_completed 1
export LD_LIBRARY_PATH=/lib:/usr/lib
cd /
exec /data/rockbox.nokia6300 >> /data/rockbox.log 2>&1
