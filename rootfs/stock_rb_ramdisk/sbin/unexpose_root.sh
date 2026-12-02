#!/bin/sh
LUN2=/config/usb_gadget/g1/functions/mass_storage.0/lun.2
if [ -e "$LUN2/file" ]; then
    echo "" > "$LUN2/file" || exit 1
fi
/sbin/busybox sync
if ! /sbin/busybox grep -q " /cache " /proc/mounts; then
    [ -b /dev/block/bootdevice/by-name/cache ] || exit 1
    /sbin/busybox mount -t vfat -o utf8,umask=000 /dev/block/bootdevice/by-name/cache /cache || exit 1
fi
[ -L /cache/rockbox_root/microSD ] && /sbin/busybox rm -f /cache/rockbox_root/microSD
[ -L /cache/rockbox_root/Internal ] && /sbin/busybox rm -f /cache/rockbox_root/Internal
/sbin/busybox mkdir -p /cache/rockbox_root/Playlists /cache/rockbox_root/Recordings /cache/rockbox_root/microSD /cache/rockbox_root/Internal
if /sbin/busybox grep -q " /mnt/media_rw/sdcard " /proc/mounts && ! /sbin/busybox grep -q " /cache/rockbox_root/microSD " /proc/mounts; then
    /sbin/busybox mount --bind /mnt/media_rw/sdcard /cache/rockbox_root/microSD
fi
if /sbin/busybox grep -q " /mnt/media_rw/internal " /proc/mounts && ! /sbin/busybox grep -q " /cache/rockbox_root/Internal " /proc/mounts; then
    /sbin/busybox mount --bind /mnt/media_rw/internal /cache/rockbox_root/Internal
fi
exit 0
