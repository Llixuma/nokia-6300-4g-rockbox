#!/bin/sh
for m in /cache/rockbox_root/microSD /cache/rockbox_root/Internal; do
    if /sbin/busybox grep -q " $m " /proc/mounts; then
        /sbin/busybox umount "$m" || exit 1
    fi
done
/sbin/busybox sync
i=0
while /sbin/busybox grep -q " /cache " /proc/mounts; do
    /sbin/busybox umount /cache && break
    i=$((i + 1))
    [ "$i" -ge 10 ] && exit 1
    /sbin/busybox usleep 100000
done
LUN2=/config/usb_gadget/g1/functions/mass_storage.0/lun.2
[ -d "$LUN2" ] || exit 1
echo 1 > "$LUN2/removable" 2>/dev/null || true
echo /dev/block/bootdevice/by-name/cache > "$LUN2/file" || exit 1
exit 0
