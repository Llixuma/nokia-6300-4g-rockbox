#!/bin/sh
trap '' HUP
cd /
PIDF=/data/usb_lun_watch.pid
if [ -r "$PIDF" ]; then
    read OLDPID < "$PIDF" 2>/dev/null
    if [ -n "$OLDPID" ] && kill -0 "$OLDPID" 2>/dev/null; then
        exit 0
    fi
fi
echo $$ > "$PIDF"
LUN_BASE=/config/usb_gadget/g1/functions/mass_storage.0
while true; do
    ONLINE=0
    if [ -r /sys/class/power_supply/usb/online ]; then
        read ONLINE < /sys/class/power_supply/usb/online 2>/dev/null
    fi
    if [ "$ONLINE" = "0" ]; then
        if [ -b /dev/block/bootdevice/by-name/userdata ] && [ -e "$LUN_BASE/lun.1/file" ]; then
            CUR1=""
            read CUR1 < "$LUN_BASE/lun.1/file" 2>/dev/null
            if [ -z "$CUR1" ]; then
                echo 1 > "$LUN_BASE/lun.1/removable" 2>/dev/null
                echo /dev/block/bootdevice/by-name/userdata > "$LUN_BASE/lun.1/file" 2>/dev/null
            fi
        fi
        if [ -b /dev/block/mmcblk1 ] && [ -e "$LUN_BASE/lun.0/file" ]; then
            CUR0=""
            read CUR0 < "$LUN_BASE/lun.0/file" 2>/dev/null
            if [ -z "$CUR0" ]; then
                echo 1 > "$LUN_BASE/lun.0/removable" 2>/dev/null
                echo /dev/block/mmcblk1 > "$LUN_BASE/lun.0/file" 2>/dev/null
            fi
        fi
    fi
    /sbin/busybox sleep 2
done
