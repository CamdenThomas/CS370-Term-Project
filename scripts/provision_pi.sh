#!/usr/bin/env bash
# Clean Raspberry Pi OS -> a Pi ready for scripts/install.sh (README, Setup).
# This script is graded indirectly: if the TA can't boot it, the TA can't grade it.
#
#   scripts/provision_pi.sh               # packages, dialout, the tools' venv
#   scripts/provision_pi.sh <OBD-MAC>     # also bind the paired dongle to /dev/obd at boot
#
# Run it on the Pi, as the user who will own the box, from the repository root
# (make deploy puts the tree in ~/carwatch). It uses sudo. Running it again changes
# nothing that is already right.
#
# Pairing is by hand, once, with the dongle powered (12 V on OBD pin 16: a parked car,
# or a bench supply on an OBD2 breakout), because it needs a button press or a PIN:
#   bluetoothctl     then: power on / scan on / pair <MAC> / trust <MAC> / quit
set -euo pipefail

MAC=${1:-}
REPO=$(cd "$(dirname "$0")/.." && pwd)
USER_NAME=$(id -un)
UNITS=/etc/systemd/system

die() { echo "provision: $*" >&2; exit 1; }

[ "$(uname -s)" = Linux ] || die "run this on the Pi, not on $(uname -s)"
[ "$(id -u)" -ne 0 ] || die "run as the box's user, not root; it calls sudo itself"
[ -f "$REPO/Makefile" ] || die "no Makefile under $REPO: run it from the repository"
if [ -n "$MAC" ]; then
    [[ $MAC =~ ^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$ ]] ||
        die "'$MAC' is not a Bluetooth address (AA:BB:CC:DD:EE:FF)"
fi

echo "== packages =="
sudo apt-get update
sudo apt-get install -y build-essential valgrind git bluez python3-venv

echo "== serial access =="
# obdd and the tools open /dev/obd, which the udev rule below gives to dialout.
if id -nG "$USER_NAME" | tr ' ' '\n' | grep -x dialout >/dev/null; then
    echo "$USER_NAME is already in dialout"
else
    sudo usermod -aG dialout "$USER_NAME"
    echo "$USER_NAME added to dialout: log out and back in before opening /dev/obd by hand"
fi

echo "== tools venv =="
# pidscan and obdlog, run by hand, need only pyserial (tools/requirements.txt); make test
# adds the rest.
[ -x "$REPO/.venv/bin/python" ] || python3 -m venv "$REPO/.venv"
"$REPO/.venv/bin/pip" install -q -r "$REPO/tools/requirements.txt"

if [ -z "$MAC" ]; then
    cat <<EOF

Done, except Bluetooth. With the dongle powered, pair it once:
  bluetoothctl     then: power on / scan on / pair <MAC> / trust <MAC> / quit
then run again with its address:
  scripts/provision_pi.sh <MAC>
EOF
    exit 0
fi

echo "== OBD2 adapter: bind $MAC to /dev/obd at boot (D-019) =="
# Evidence, not a guess (CLAUDE.md 8.4): newer bluez builds may leave rfcomm out.
RFCOMM=$(command -v rfcomm || true)
[ -n "$RFCOMM" ] || die "this Pi's bluez has no rfcomm tool: paste 'dpkg -L bluez | grep -i rfcomm' and 'bluetoothctl --version' into the board item 'bench' before going on"
bluetoothctl info "$MAC" 2>/dev/null | grep "Paired: yes" >/dev/null ||
    die "$MAC is not paired: pair and trust it with bluetoothctl first"

# rfcomm bind makes /dev/rfcomm0 at once; the Bluetooth link itself opens only when a
# program opens the device, so the unit succeeds with the dongle asleep or away.
sudo tee "$UNITS/carwatch-rfcomm.service" >/dev/null <<EOF
[Unit]
Description=carwatch: bind the OBD2 dongle $MAC to /dev/rfcomm0
After=bluetooth.service
Requires=bluetooth.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$RFCOMM bind 0 $MAC 1
ExecStop=$RFCOMM release 0

[Install]
WantedBy=multi-user.target
EOF

# Consumers open /dev/obd, never an rfcomm number (docs/HARDWARE.md).
sudo tee /etc/udev/rules.d/99-obd.rules >/dev/null <<'EOF'
KERNEL=="rfcomm0", SYMLINK+="obd", MODE="0660", GROUP="dialout"
EOF
sudo udevadm control --reload

sudo systemctl daemon-reload
sudo systemctl enable --now carwatch-rfcomm.service
sudo udevadm trigger --subsystem-match=tty

echo
ls -l /dev/rfcomm0 /dev/obd || die "/dev/obd did not appear: paste 'udevadm info /dev/rfcomm0'"
echo "/dev/obd is bound at every boot. Next: make && make test, then scripts/install.sh."
