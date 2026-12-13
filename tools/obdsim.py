#!/usr/bin/env python3
"""The fake OBD2 port: an ELM327 emulator on a pty, driven by a scripted drive or a
recorded one.

By default everything it says is synthetic: its reset banner contains "SIM", and obdlog
and obdd label any session against it `src=synth` (CLAUDE.md 2.7). With --capture it
serves a drive tools/obdlog.py recorded, reply bytes as the car sent them, looping; its
banner then says "REPLAY" and obdd labels the session `replay` (a synth capture keeps
the SIM banner). It is for development, tests and the demo bench, never a data source
for the soak (D-023).

    tools/obdsim.py --link data/obd-sim       # then point a tool at data/obd-sim
    tools/obdsim.py --capture captures/forester/<time>/drive.jsonl --link /tmp/obd
    tools/obdsim.py --capture ... --device /dev/cu.Bluetooth-Incoming-Port

--device serves on a serial device that already exists, such as a laptop's Bluetooth
serial port, instead of making a pty. Faults on cue, for the demo: SIGUSR1 toggles
silence (the adapter stops answering, as a dongle pulled out would), and SIGUSR2 toggles
NO DATA for the --drop-pid PIDs (default 10, the MAF, like the soak's unplugged sensor).

--pos-file saves how far into the drive it is, once a second, written so a power cut
leaves the old position or the new one, never a torn one; the next start with the same
--pos-file and no --start goes on from there, so the demo bench resumes the drive after
a USB-C pull. --start sets the position by hand, in seconds.
"""
# cspell:words NOCTTY RDWR REPLAYCARWATCH SIGUSR getpid CREAT WRONLY
import argparse
import bisect
import json
import math
import os
import select
import signal
import sys
import threading
import time
import tty

BANNER = "ELM327 v1.5 (carwatch SIM)"
REPLAY_BANNER = "ELM327 v1.5 (carwatch REPLAY)"
REPLAY_VIN = "REPLAYCARWATCH001"   # never the recorded car's: obdlog keeps only a hash
PROTOCOL = "AUTO, ISO 15765-4 (CAN 11/500)"
SIM_VIN = "SIMCARWATCH000001"   # 17 characters, obviously not a real car

# The phases of one 140 s drive cycle, which repeats.
CYCLE = 140.0


def _speed(t):
    """km/h: idle 0-20 s, accelerate to 80 by 40 s, cruise to 80 s, brake to 0 by 100 s."""
    x = t % CYCLE
    if x < 20:
        return 0.0
    if x < 40:
        return 80 * (1 - math.cos(math.pi * (x - 20) / 20)) / 2
    if x < 80:
        return 80 + 3 * math.sin(2 * math.pi * (x - 40) / 20)
    if x < 100:
        return 80 * (1 + math.cos(math.pi * (x - 80) / 20)) / 2
    return 0.0


# km/h at which each upshift happens, and engine rpm per km/h in each gear.
_SHIFTS = (18, 35, 55, 75)
_RPM_PER_KMH = (100, 60, 42, 32, 26)


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def vehicle_state(t):
    """Every modeled PID's value at t seconds after the engine started."""
    v = _speed(t)
    accel = _speed(t + 0.5) - _speed(t - 0.5)       # km/h per s
    gear = sum(v >= s for s in _SHIFTS)
    rpm = _clamp(v * _RPM_PER_KMH[gear], 780 + 15 * math.sin(t * 3.1), 5800)
    load = _clamp(20 + v * 0.15 + accel * 6, 8, 95)
    return {
        0x04: load,
        0x05: 25 + 65 * (1 - math.exp(-t / 240)),
        0x06: 3 * math.sin(2 * math.pi * t / 7) + 1.5 * math.sin(2 * math.pi * t / 2.3),
        0x07: 2.3 + 0.5 * math.sin(t / 300),
        0x0B: _clamp(28 + load * 0.72, 20, 101),
        0x0C: rpm,
        0x0D: v,
        0x0E: _clamp(8 + rpm / 400 - load / 20, -10, 50),
        0x0F: 28 + 10 * (1 - math.exp(-t / 400)),
        0x10: rpm * load / 6000,
        0x11: _clamp(load * 0.8 - 2, 0, 100),
        0x14: 0.45 + 0.4 * math.sin(2 * math.pi * t),
        0x15: 0.62 + 0.03 * math.sin(t / 5),
        0x1F: t,
        0x33: 99.0,
        0x42: 14.1 + 0.05 * math.sin(t / 3),
        0x46: 16.0,
    }


def _b(v):
    return bytes([int(_clamp(round(v), 0, 255))])


def _u16(v):
    return int(_clamp(round(v), 0, 65535)).to_bytes(2, "big")


# The inverse of obdlib's decode, per modeled PID.
ENCODE = {
    0x04: lambda v: _b(v * 255 / 100),
    0x05: lambda v: _b(v + 40),
    0x06: lambda v: _b(v * 128 / 100 + 128),
    0x07: lambda v: _b(v * 128 / 100 + 128),
    0x0B: _b,
    0x0C: lambda v: _u16(v * 4),
    0x0D: _b,
    0x0E: lambda v: _b((v + 64) * 2),
    0x0F: lambda v: _b(v + 40),
    0x10: lambda v: _u16(v * 100),
    0x11: lambda v: _b(v * 255 / 100),
    0x14: lambda v: _b(v * 200) + b"\x80",
    0x15: lambda v: _b(v * 200) + b"\x80",
    0x1F: _u16,
    0x33: _b,
    0x42: lambda v: _u16(v * 1000),
    0x46: lambda v: _b(v + 40),
}
MODELED = sorted(ENCODE)


def _bitmap(base):
    """The support bitmap for the block after `base`, chaining to the next block."""
    bits = 0
    for pid in MODELED:
        if base < pid < base + 0x20:
            bits |= 1 << (31 - (pid - base - 1))
    if any(pid > base + 0x20 for pid in MODELED):
        bits |= 1   # base + 0x20: the next block exists
    return bits.to_bytes(4, "big")


def _hex(data):
    return " ".join(f"{x:02X}" for x in data) + " "


class Capture:
    """A drive recorded by tools/obdlog.py: each PID's reply bytes at each moment.

    raw(pid, t) is the last reply recorded at or before t seconds into the drive, which
    loops; only the first ECU's line is kept, as obdd keeps it.
    """

    def __init__(self, path):
        self.src, self.supported, self.static = "live", set(), {}
        self.protocol, self.voltage = PROTOCOL, "13.7V"
        times, t0 = {}, None
        with open(path) as f:
            for line in f:
                r = json.loads(line)
                if r.get("type") == "header":
                    self.src = r.get("src", "live")
                    self.supported = {int(p, 16) for p in r.get("supported", [])}
                    self.protocol = r.get("protocol") or PROTOCOL
                    self.voltage = r.get("voltage") or self.voltage
                    for pid, v in (r.get("static") or {}).items():
                        if v.get("raw_all"):
                            self.static[int(pid, 16)] = bytes.fromhex(v["raw_all"][0])
                elif r.get("type") == "sample" and r.get("raw"):
                    t0 = r["t_mono"] if t0 is None else t0
                    times.setdefault(int(r["pid"], 16), []).append(
                        (r["t_mono"] - t0, bytes.fromhex(r["raw"])))
        if not times:
            raise ValueError(f"{path}: no samples with reply bytes")
        self.duration = max(t for rows in times.values() for t, _ in rows) + 1.0
        self.pids = {pid: ([t for t, _ in rows], [b for _, b in rows])
                     for pid, rows in times.items()}

    def raw(self, pid, t):
        if pid in self.static:
            return self.static[pid]
        if pid not in self.pids:
            return None
        ts, data = self.pids[pid]
        i = bisect.bisect_right(ts, t % self.duration) - 1
        return data[max(i, 0)]


class Simulator:
    """ELM327 command handling, without any I/O. `handle` returns the full reply text.

    `two_ecu` lists PIDs that a second, synthetic ECU (a transmission controller) also
    answers, on a second line after the engine's, as real cars often do for 05, 0C and
    0D. With headers off nothing in the reply says which line came from which ECU.
    """

    def __init__(self, two_ecu=(), capture=None, drop=()):
        self.two_ecu = frozenset(two_ecu)
        self.capture = capture
        self.banner = (REPLAY_BANNER if capture and capture.src in ("live", "replay")
                       else BANNER)
        self.drop = frozenset(drop)
        self.silent = False        # faults on cue: no reply at all
        self.dropping = False      # NO DATA for the PIDs in drop
        self._reset()

    def _reset(self):
        self.echo = True
        self.searched = False

    def handle(self, cmd, t):
        cmd = cmd.strip().upper().replace(" ", "")
        lines = self._answer(cmd, t)
        text = "\r".join(lines) + "\r\r>"
        return (cmd + "\r" + text) if self.echo else text

    def _answer(self, cmd, t):
        if cmd in ("ATZ", "ATWS"):
            self._reset()
            return ["", self.banner]
        if cmd == "ATI":
            return [self.banner]
        if cmd in ("ATE0", "ATE1"):
            self.echo = cmd == "ATE1"
            return ["OK"]
        if cmd == "ATDP":
            return [self.capture.protocol if self.capture else PROTOCOL]
        if cmd == "ATRV":
            if self.capture:
                return [self.capture.voltage]
            return [f"{vehicle_state(t)[0x42] - 0.3:.1f}V"]
        if cmd.startswith("AT") and len(cmd) > 2:
            return ["OK"]
        if len(cmd) == 4 and all(c in "0123456789ABCDEF" for c in cmd):
            banner = [] if self.searched else ["SEARCHING..."]
            self.searched = True
            return banner + self._obd(int(cmd[:2], 16), int(cmd[2:], 16), t)
        return ["?"]

    def _obd(self, mode, pid, t):
        if mode == 0x01 and self.dropping and pid in self.drop:
            return ["NO DATA"]
        if mode == 0x01 and self.capture:
            if pid % 0x20 == 0 and (pid == 0 or max(self.capture.supported, default=0) > pid):
                return [_hex(bytes([0x41, pid]) + self._capture_bitmap(pid))]
            data = self.capture.raw(pid, t)
            return [_hex(bytes([0x41, pid]) + data)] if data is not None else ["NO DATA"]
        if mode == 0x01:
            if pid % 0x20 == 0 and (pid == 0 or pid in self._supported()):
                return [_hex(bytes([0x41, pid]) + _bitmap(pid))]
            if pid in ENCODE:
                line = _hex(bytes([0x41, pid]) + ENCODE[pid](vehicle_state(t)[pid]))
                # The second ECU relays the same quantity, so its line is the same bytes.
                return [line, line] if pid in self.two_ecu else [line]
            return ["NO DATA"]
        if mode == 0x09 and pid == 0x00:
            return [_hex(bytes([0x49, 0x00, 0x40, 0, 0, 0]))]
        if mode == 0x09 and pid == 0x02:
            vin = REPLAY_VIN if self.capture else SIM_VIN
            body = bytes([0x49, 0x02, 0x01]) + vin.encode("ascii")
            frames = [body[:6]] + [body[i:i + 7] for i in range(6, len(body), 7)]
            return [f"{len(body):03X}"] + [f"{i}: {_hex(f)}" for i, f in enumerate(frames)]
        return ["NO DATA"]

    def _capture_bitmap(self, base):
        """As _bitmap, from the capture's list, which leaves out the block markers."""
        bits = 0
        for pid in self.capture.supported:
            if base < pid < base + 0x20:
                bits |= 1 << (31 - (pid - base - 1))
        if any(pid > base + 0x20 for pid in self.capture.supported):
            bits |= 1
        return bits.to_bytes(4, "big")

    def _supported(self):
        found = set()
        for base in (0x00, 0x20, 0x40):
            if base and base not in found:
                break
            bits = int.from_bytes(_bitmap(base), "big")
            found |= {base + 1 + i for i in range(32) if bits & (1 << (31 - i))}
        return found


def save_position(path, t):
    """Write t (seconds into the drive) to path: a temporary file, fsync, rename, then
    fsync the directory, so a power cut leaves the old position or the new one."""
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    try:
        os.write(fd, f"{t:.3f}\n".encode("ascii"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    dfd = os.open(os.path.dirname(os.path.abspath(path)), os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def load_position(path):
    """The position save_position wrote, or 0.0 when there is none or it does not read."""
    try:
        with open(path) as f:
            return max(0.0, round(float(f.read().strip()), 3))
    except (OSError, ValueError):
        return 0.0


class PtyServer:
    """Serve a Simulator on a pty, optionally behind a symlink (as /dev/obd is, D-019), or
    on an existing serial device."""

    def __init__(self, link=None, latency=0.04, speed=1.0, two_ecu=(), capture=None,
                 drop=(), device=None, start=0.0):
        self.link, self.latency, self.speed, self.device = link, latency, speed, device
        self.start = start
        self.sim = Simulator(two_ecu, capture, drop)
        self._stop = threading.Event()

    def __enter__(self):
        if self.device:
            fd = os.open(self.device, os.O_RDWR | os.O_NOCTTY)
            tty.setraw(fd)
            self.master, self.slave, self.path = fd, os.dup(fd), self.device
        else:
            self.master, self.slave = os.openpty()
            tty.setraw(self.slave)
            self.path = os.ttyname(self.slave)
        if self.link:
            if os.path.lexists(self.link):
                os.unlink(self.link)
            os.symlink(self.path, self.link)
        self._t0 = time.monotonic()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()
        return self

    def position(self):
        """Seconds into the drive: where it started plus the time since, scaled."""
        return self.start + (time.monotonic() - self._t0) * self.speed

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=2)
        os.close(self.master)
        os.close(self.slave)
        if self.link and os.path.islink(self.link):
            os.unlink(self.link)

    def _serve(self):
        buf = b""
        while not self._stop.is_set():
            ready, _, _ = select.select([self.master], [], [], 0.05)
            if not ready:
                continue
            try:
                buf += os.read(self.master, 1024)
            except OSError:
                return
            while b"\r" in buf:
                line, buf = buf.split(b"\r", 1)
                cmd = line.replace(b"\n", b"").decode("ascii", errors="replace")
                if not cmd.strip() or self.sim.silent:
                    continue
                if self.latency and not cmd.strip().upper().startswith("AT"):
                    time.sleep(self.latency)
                t = self.position()
                try:
                    os.write(self.master, self.sim.handle(cmd, t).encode("ascii"))
                except OSError:
                    return


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--link", default="data/obd-sim", help="symlink to create to the pty")
    ap.add_argument("--latency", type=float, default=0.04,
                    help="seconds per OBD request, roughly a Bluetooth adapter")
    ap.add_argument("--speed", type=float, default=1.0, help="drive-profile time scale")
    ap.add_argument("--two-ecu", default="",
                    help="hex PIDs a second ECU also answers, e.g. 05,0C,0D")
    ap.add_argument("--capture", help="serve this obdlog drive instead of the scripted one")
    ap.add_argument("--device", help="serve on this serial device instead of a new pty")
    ap.add_argument("--drop-pid", default="10",
                    help="hex PIDs SIGUSR2 turns to NO DATA, e.g. 10 or 10,0F")
    ap.add_argument("--start", type=float,
                    help="seconds into the drive to start at (default: --pos-file's, or 0)")
    ap.add_argument("--pos-file", help="save the drive's position here once a second")
    args = ap.parse_args()
    start = args.start
    if start is None:
        start = load_position(args.pos_file) if args.pos_file else 0.0
    two = [int(p, 16) for p in args.two_ecu.split(",") if p.strip()]
    drop = [int(p, 16) for p in args.drop_pid.split(",") if p.strip()]
    capture = Capture(args.capture) if args.capture else None
    link = None if args.device else args.link
    if link:
        os.makedirs(os.path.dirname(link) or ".", exist_ok=True)
    with PtyServer(link, args.latency, args.speed, two, capture, drop, args.device,
                   start) as srv:
        def toggle(sig, _frame):
            if sig == signal.SIGUSR1:
                srv.sim.silent = not srv.sim.silent
                print(f"obdsim: silent={srv.sim.silent}", file=sys.stderr)
            else:
                srv.sim.dropping = not srv.sim.dropping
                print(f"obdsim: dropping {args.drop_pid}={srv.sim.dropping}",
                      file=sys.stderr)
        signal.signal(signal.SIGUSR1, toggle)
        signal.signal(signal.SIGUSR2, toggle)
        what = (f"{args.capture}, labeled {'replay' if 'REPLAY' in srv.sim.banner else 'synth'}"
                if capture else "a scripted drive, labeled synth")
        print(f"obdsim: ELM327 on {srv.path}" + (f" (link {link})" if link else "") +
              f", serving {what}; kill -USR1 {os.getpid()} toggles silence, -USR2 drops "
              f"{args.drop_pid}. Ctrl-C to stop." +
              (f" Starting {start:.1f} s into the drive." if start else ""), file=sys.stderr)
        try:
            while True:
                time.sleep(1)
                if args.pos_file:
                    try:
                        save_position(args.pos_file, srv.position())
                    except OSError as e:
                        print(f"obdsim: cannot save the position: {e}", file=sys.stderr)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
