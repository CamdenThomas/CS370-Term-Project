#!/usr/bin/env bash
# The read-only root (board rofs #190; DESIGN.md §6): every key-off is a power cut, so the
# operating system is never written, and only the log disk is.
#
#   scripts/rofs.sh logdisk /dev/sdX   # once: the USB stick becomes the log disk (ERASES it)
#   scripts/rofs.sh on                 # the root becomes a RAM overlay from the next boot
#   scripts/rofs.sh off                # back to a writable root from the next boot
#   scripts/rofs.sh status             # what this boot has; fails if the log is not on disk
#   scripts/rofs.sh journal            # keep the journal on the log disk (logdisk does it too)
#
# logdisk formats the stick ext4 (after you type ERASE), copies /var/lib/carwatch onto it,
# and mounts it there by UUID at every boot, with the systemd journal kept on it too
# (/var/lib/carwatch/journal bound on /var/log/journal), so neither is lost with the RAM
# overlay. carwatch.service then requires the mount: without the stick it does not start,
# rather than write a log to RAM. Raspberry Pi OS keeps the journal in RAM whatever is
# mounted there (Storage=volatile, /usr/lib/systemd/journald.conf.d/
# 40-rpi-volatile-storage.conf, to spare the SD card), so logdisk and journal add a
# journald drop-in that sorts after it, Storage=persistent: measured on the Pi 2026-12-04,
# where the bind mount alone left "no persistent journal was found".
#
# on installs overlayroot and puts overlayroot=tmpfs:recurse=0 on the kernel command
# line. recurse=0 matters: overlayroot's default, recurse=1, also makes every other fstab
# mount read-only, the log disk included (overlayroot.conf; raspberrypi/bookworm-feedback
# #137). Changes to the root while it is on vanish at the next boot: to update the box,
# `scripts/rofs.sh off`, reboot, pull and install, `scripts/rofs.sh on`, reboot.
# cspell:words overlayroot sfdisk wipefs noatime nofail initramfs lsblk mkfs lsinitramfs udevadm
set -euo pipefail

LOGDISK=/var/lib/carwatch
LABEL=carwatch-log
PARAM="overlayroot=tmpfs:recurse=0"
DROPIN=/etc/systemd/system/carwatch.service.d/logdisk.conf
JOURNALD=/etc/systemd/journald.conf.d/90-carwatch.conf
USER_NAME=$(id -un)

die() { echo "rofs: $*" >&2; exit 1; }
cmdline() {
    local c=/boot/firmware/cmdline.txt
    [ -f "$c" ] || c=/boot/cmdline.txt
    [ -f "$c" ] || die "no cmdline.txt under /boot/firmware or /boot"
    echo "$c"
}
root_is_overlay() { [ "$(findmnt -n -o FSTYPE /)" = overlay ]; }

[ "$(uname -s)" = Linux ] || die "run this on the Pi, not on $(uname -s)"
[ "$(id -u)" -ne 0 ] || die "run as the box's user, not root; it calls sudo itself"

status() {
    local bad=0 c src fs opts
    c=$(cmdline) || return 1
    if root_is_overlay; then echo "root:     read-only, RAM overlay (this boot)"
    else echo "root:     writable (this boot)"; fi
    if grep -qF "$PARAM" "$c"; then
        echo "next boot: overlay on ($PARAM)"
        if ! root_is_overlay; then
            echo "  FAIL: the overlay is asked for but this boot's root is writable: a reboot is"
            echo "        pending, or the initramfs has no overlayroot (scripts/rofs.sh off)"
            bad=1
        fi
    else
        echo "next boot: overlay off"
    fi
    src=$(findmnt -n -o SOURCE "$LOGDISK" 2>/dev/null || true)
    fs=$(findmnt -n -o FSTYPE -T "$LOGDISK/log" 2>/dev/null || true)
    opts=$(findmnt -n -o OPTIONS -T "$LOGDISK/log" 2>/dev/null || true)
    echo "log disk: ${src:-not mounted} fs=${fs:-?} opts=${opts:-?}"
    if [ -z "$src" ]; then
        echo "  FAIL: $LOGDISK is not a mount of its own"; bad=1
    fi
    case "$fs" in
        ext4) ;;
        *) echo "  FAIL: the log is on '$fs', not the ext4 log disk: it would not survive"; bad=1 ;;
    esac
    case ",$opts," in *,rw,*) ;; *) echo "  FAIL: the log disk is not mounted read-write"; bad=1 ;; esac
    if [ "$bad" -eq 0 ]; then
        if touch "$LOGDISK/log/.rofs-probe" && sync && rm -f "$LOGDISK/log/.rofs-probe"; then
            echo "  a write to the log directory and sync: ok"
        else
            echo "  FAIL: cannot write the log directory"; bad=1
        fi
    fi
    local mid
    mid=$(cat /etc/machine-id 2>/dev/null || true)
    if [ -z "$(findmnt -n -o SOURCE /var/log/journal 2>/dev/null || true)" ]; then
        echo "journal:  not on the log disk (lost at key-off)"
    elif [ -n "$mid" ] && [ -f "/var/log/journal/$mid/system.journal" ]; then
        echo "journal:  on the log disk, kept across boots"
    else
        echo "journal:  the log disk is mounted for it, but journald keeps it in RAM (lost at"
        echo "          key-off): scripts/rofs.sh journal"
    fi
    [ "$bad" -eq 0 ]
}

logdisk() {
    local dev=${1:-} part uuid mnt
    [ -n "$dev" ] || die "usage: scripts/rofs.sh logdisk /dev/sdX (lsblk lists the disks)"
    dev=$(readlink -f "$dev")
    root_is_overlay && die "the root is the RAM overlay now: scripts/rofs.sh off, reboot, then this"
    [ -b "$dev" ] || die "$dev is not a block device"
    [ "$(lsblk -dno TYPE "$dev")" = disk ] || die "$dev is a partition; name the whole stick, as /dev/sda"
    [ "$(lsblk -dno TRAN "$dev")" = usb ] || die "$dev is not a USB disk"
    local rootdisk
    rootdisk=$(lsblk -no PKNAME "$(findmnt -n -o SOURCE /)" 2>/dev/null || true)
    [ "/dev/$rootdisk" != "$dev" ] || die "$dev holds the root filesystem"
    findmnt -n -S "LABEL=$LABEL" >/dev/null 2>&1 &&
        die "a $LABEL disk is already mounted: nothing to do (scripts/rofs.sh status)"

    echo "This ERASES everything on:"
    lsblk -o NAME,SIZE,MODEL,FSTYPE,LABEL,MOUNTPOINTS "$dev"
    read -r -p "Type ERASE to format it as the log disk: " answer
    [ "$answer" = ERASE ] || die "not erased; nothing was changed"

    echo "== stop carwatch while its log moves =="
    sudo systemctl stop carwatch.service || true
    for p in $(lsblk -lno NAME "$dev" | tail -n +2); do sudo umount "/dev/$p" 2>/dev/null || true; done

    echo "== partition and format =="
    sudo wipefs -a "$dev"
    printf 'label: gpt\n,,L\n' | sudo sfdisk -q "$dev"
    sudo partprobe "$dev" 2>/dev/null || true
    sudo udevadm settle
    part=$(lsblk -lno NAME "$dev" | sed -n 2p)
    [ -n "$part" ] || die "no partition appeared on $dev"
    part=/dev/$part
    sudo mkfs.ext4 -q -F -L "$LABEL" "$part"
    uuid=$(sudo blkid -s UUID -o value "$part")
    [ -n "$uuid" ] || die "no UUID for $part"

    echo "== copy $LOGDISK onto it =="
    mnt=$(mktemp -d)
    sudo mount "$part" "$mnt"
    sudo install -d -m 0755 "$LOGDISK"
    sudo cp -a "$LOGDISK/." "$mnt/"
    sudo install -d -m 0755 -o "$USER_NAME" -g "$USER_NAME" "$mnt/log"
    sudo install -d -m 2755 -o root -g systemd-journal "$mnt/journal"
    sudo umount "$mnt"
    rmdir "$mnt"

    echo "== mount it at every boot =="
    sudo sed -i -e "\|[[:space:]]$LOGDISK[[:space:]]|d" -e "\|^$LOGDISK/journal[[:space:]]|d" /etc/fstab
    [ -z "$(tail -c 1 /etc/fstab)" ] || echo | sudo tee -a /etc/fstab >/dev/null
    {
        echo "UUID=$uuid $LOGDISK ext4 defaults,noatime,nofail,x-systemd.device-timeout=20s 0 2"
        echo "$LOGDISK/journal /var/log/journal none bind,nofail,x-systemd.requires-mounts-for=$LOGDISK 0 0"
    } | sudo tee -a /etc/fstab >/dev/null
    sudo install -d -m 0755 /var/log/journal "$(dirname "$DROPIN")"
    printf '[Unit]\n# The log is on the USB log disk (scripts/rofs.sh): never write it to RAM.\nRequiresMountsFor=%s\n' \
        "$LOGDISK" | sudo tee "$DROPIN" >/dev/null
    sudo systemctl daemon-reload
    sudo mount "$LOGDISK"
    sudo mount /var/log/journal
    journal
    sudo systemctl start carwatch.service
    echo
    status || die "the log disk is not right: see above"
    echo
    echo "The log disk is ready. Reboot once and run scripts/rofs.sh status to see it come back."
}

journal() {
    echo "== keep the journal on the log disk =="
    [ -n "$(findmnt -n -o SOURCE /var/log/journal 2>/dev/null || true)" ] ||
        die "/var/log/journal is not mounted from the log disk: scripts/rofs.sh logdisk first"
    sudo install -d -m 0755 "$(dirname "$JOURNALD")"
    printf '[Journal]\n# The journal is on the USB log disk (scripts/rofs.sh): keep it across key-offs.\nStorage=persistent\n' |
        sudo tee "$JOURNALD" >/dev/null
    sudo systemctl restart systemd-journald
    sudo journalctl --flush
    systemd-analyze cat-config systemd/journald.conf | grep -E '^Storage=' | tail -n 1
}

on() {
    local c
    c=$(cmdline)
    status >/dev/null || die "the log disk is not ready (scripts/rofs.sh status says why): not turning the overlay on"
    root_is_overlay && die "the overlay is already on"
    local cfg
    cfg=$(dirname "$c")/config.txt
    grep -q '^auto_initramfs=1' "$cfg" 2>/dev/null ||
        die "$cfg has no auto_initramfs=1: overlayroot lives in the initramfs, which this boot may not load"
    dpkg -s overlayroot >/dev/null 2>&1 || sudo apt-get install -y overlayroot
    sudo update-initramfs -u -k all
    local initrd
    initrd=$(dirname "$c")/initramfs8
    if [ -f "$initrd" ] && ! lsinitramfs "$initrd" 2>/dev/null | grep overlayroot >/dev/null; then
        die "$initrd has no overlayroot after update-initramfs: the overlay would not come up; nothing on the command line was changed"
    fi
    sudo sed -i -e '1s/ *overlayroot=[^ ]*//g' -e "1s/^/$PARAM /" "$c"
    echo "kernel command line: $(cat "$c")"
    echo "From the next boot the root is read-only. Now: sudo reboot, then scripts/rofs.sh status"
    echo "If it does not boot: take the SD card to the laptop, open cmdline.txt on its boot"
    echo "partition, delete '$PARAM ', and put the card back."
}

off() {
    local c
    c=$(cmdline)
    sudo sed -i -e '1s/ *overlayroot=[^ ]*//g' -e '1s/^ *//' "$c"
    echo "kernel command line: $(cat "$c")"
    echo "From the next boot the root is writable again. Now: sudo reboot"
}

case "${1:-}" in
    logdisk) logdisk "${2:-}" ;;
    on) on ;;
    off) off ;;
    status) status || exit 1 ;;
    journal) journal ;;
    *) die "usage: scripts/rofs.sh logdisk /dev/sdX | on | off | status | journal" ;;
esac
