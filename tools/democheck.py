#!/usr/bin/env python3
"""The demo's health panel, on the laptop: everything about the box that can be read,
every 3 s, without touching the demo.

    tools/democheck.py                         # camden@raspberrypi.local
    tools/democheck.py camden@192.168.4.1      # on the box's access point
    tools/democheck.py --probe                 # on the Pi: one JSON line every 3 s

On the laptop it keeps one SSH connection open to the Pi running `--probe`, and redraws a
full-screen panel from each line it sends. When the Pi stops answering (the USB-C cable
pulled, a boot) it says so, with the time, and keeps trying, so it needs no restart after
a power cut. Ctrl-C quits.

On the Pi, `--probe` only reads (CLAUDE.md 2.5: none of this is product code):
  * the supervisor's `status` on the demo bench's ctl.sock, else carwatch.service's
  * the clock: the verdict carwatch-clock.service wrote at boot, and a read of the clock
    module now through /sys/class/rtc/rtc0/time, which asks the chip each time, so a
    module pulled after the boot shows as not answering while time is still trusted
  * power and heat: `vcgencmd get_throttled` decoded, the SoC temperature
  * the light: the pattern the supervisor drives, and who holds GPIO 17 and 27; a bare
    LED cannot be sensed, so whether it is plugged in cannot be read
  * storage: the log's segments and size, the SD card's free space, samples per second,
    sessions and the last recovery, read with cwlog.Follower (committed records only)
  * Wi-Fi: the access point's connection, the devices wlan0 has seen, and whether
    statusd's /api/status answers on the box itself
  * the last faults and the open alerts from the log, the bench's last ERROR lines, and
    whether obdsim is running, silenced or dropping the MAF
"""
# cspell:words bavail democheck demoview frsize gpioinfo nmcli segs statvfs strerror
import argparse
import datetime as dt
import json
import os
import re
import select
import subprocess
import sys
import time
import urllib.request

import cwlog

DEMO_DIR = "/var/lib/carwatch/demo"
SERVICE_SOCK = "/run/carwatch/ctl.sock"
SERVICE_LOG = "/var/lib/carwatch/log"
CLOCK_STATE = "/run/carwatch-clock.state"
RTC_TIME = "/sys/class/rtc/rtc0/time"
GPIO_LINES = (17, 27)
EVERY_S = 3.0

# vcgencmd get_throttled's bits (Raspberry Pi documentation).
THROTTLE_BITS = {0: "under-voltage", 1: "arm frequency capped", 2: "throttled",
                 3: "soft temperature limit"}

FAULT_CODES = {cwlog.EV_SUP_CHILD_EXIT, cwlog.EV_SUP_CHILD_FAILED, cwlog.EV_SUP_RING_BACKLOG,
               cwlog.EV_OBD_LINK_LOST, cwlog.EV_OBD_RECONNECTED, cwlog.EV_OBD_PID_ABSENT,
               cwlog.EV_OBD_PID_PRESENT, cwlog.EV_OBD_MIL_ON, cwlog.EV_ANA_ALERT,
               cwlog.EV_ANA_CLEAR, cwlog.EV_OBD_ADAPTER_RESET}


# --- reading the Pi --------------------------------------------------------------------

def run(cmd, timeout=2.0):
    """A command's stdout, or None when it is missing, fails or hangs."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def read_text(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def rtc_now(path=RTC_TIME):
    """{"ok": True, "time": ...} when the clock module answers, else {"ok": False,
    "why": ...}: no device at all, or the read failing (the chip gone)."""
    if not os.path.exists(path):
        return {"ok": False, "why": "no clock device (no rtc0)"}
    try:
        with open(path) as f:
            return {"ok": True, "time": f.read().strip()}
    except OSError as e:
        return {"ok": False, "why": os.strerror(e.errno) if e.errno else str(e)}


def decode_throttled(text):
    """vcgencmd's `throttled=0x50000` as {"raw", "now": [...], "since_boot": [...]}."""
    m = re.search(r"0x([0-9a-fA-F]+)", text or "")
    if not m:
        return None
    v = int(m[1], 16)
    return {"raw": f"0x{v:x}",
            "now": [w for b, w in THROTTLE_BITS.items() if v & (1 << b)],
            "since_boot": [w for b, w in THROTTLE_BITS.items() if v & (1 << (b + 16))]}


def gpio_holders(text, lines=GPIO_LINES):
    """{line: consumer or None} from gpioinfo's output."""
    out = {n: None for n in lines}
    for row in (text or "").splitlines():
        m = re.match(r"\s*line\s+(\d+):", row)
        if m and int(m[1]) in out:
            c = re.search(r'consumer="([^"]*)"', row) or re.search(r'"[^"]*"\s+"([^"]*)"',
                                                                    row)
            out[int(m[1])] = c[1] if c and c[1] not in ("unused", "") else None
    return out


def neighbors(text):
    """Devices wlan0 has heard from lately, from `ip -4 neigh show dev wlan0`."""
    return sum(1 for row in (text or "").splitlines()
               if re.search(r"\b(REACHABLE|STALE|DELAY|PROBE)\b", row))


def statusd_answers(hosts=("127.0.0.1", "192.168.4.1"), port=8080):
    """The first host:port whose /api/status answers 200 on the box itself, or None."""
    for h in hosts:
        try:
            with urllib.request.urlopen(f"http://{h}:{port}/api/status", timeout=1) as r:
                if r.status == 200:
                    return f"{h}:{port}"
        except OSError:
            continue
    return None


class Log:
    """Running counts over a log directory, kept up to date with cwlog.Follower."""

    def __init__(self, path):
        self.path, self.follower = path, cwlog.Follower(path)
        self.samples, self.boots, self.faults, self.alerts = 0, [], [], {}
        self.rate, self._last = 0.0, None

    def poll(self):
        new = self.follower.poll()
        n = 0
        for r in new:
            if r.kind == cwlog.SAMPLE:
                n += 1
            elif r.kind == cwlog.BOOT:
                prev_end, cut, lost = r.boot_info()
                self.boots.append({"boot": r.boot, "prev_end": prev_end, "cut": cut,
                                   "lost": lost})
                self.alerts = {}     # analyzed starts over each boot; its clears do too
            elif r.kind == cwlog.EVENT:
                code, text = r.event()
                if code in FAULT_CODES:
                    self.faults = (self.faults + [{"t": r.wall_ns / 1e9, "code":
                                                   cwlog.event_name(code), "text": text}])[-5:]
                f = cwlog.fields(text)
                key = f"{f.get('area', '?')}/{f.get('pid', '-')}"
                if code == cwlog.EV_ANA_ALERT:
                    self.alerts[key] = text
                elif code == cwlog.EV_ANA_CLEAR:
                    self.alerts.pop(key, None)
        now = time.monotonic()
        if self._last is not None and now > self._last:
            self.rate = n / (now - self._last)
        self._last = now
        self.samples += n

    def summary(self):
        segs = [os.path.join(self.path, s) for s in os.listdir(self.path)
                if s.endswith(".cwr")] if os.path.isdir(self.path) else []
        st = os.statvfs(self.path) if os.path.isdir(self.path) else None
        return {"dir": self.path, "segments": len(segs),
                "bytes": sum(os.path.getsize(s) for s in segs),
                "free": st.f_bavail * st.f_frsize if st else None,
                "samples": self.samples, "rate": round(self.rate, 1),
                "boots": len(self.boots), "last_boot": self.boots[-1] if self.boots else None,
                "faults": self.faults, "alerts": list(self.alerts.values())}


def bench_lines(demo_dir):
    """The bench's last ERROR lines and obdsim's state, from supervisor.out."""
    out = {"errors": [], "silent": False, "dropping": False, "obdsim": False}
    try:
        with open(os.path.join(demo_dir, "supervisor.out"), errors="replace") as f:
            tail = f.readlines()[-2000:]
    except OSError:
        tail = []
    for line in tail:
        if " ERROR " in line or " FATAL " in line:
            out["errors"] = (out["errors"] + [line.strip()[:160]])[-5:]
        m = re.search(r"obdsim: silent=(True|False)", line)
        if m:
            out["silent"] = m[1] == "True"
        m = re.search(r"obdsim: dropping \S+=(True|False)", line)
        if m:
            out["dropping"] = m[1] == "True"
        if "obdsim: ELM327 on" in line:
            out["silent"] = out["dropping"] = False
    pid = read_text(os.path.join(demo_dir, "obdsim.pid"))
    if pid and pid.isdigit():
        try:
            os.kill(int(pid), 0)
            out["obdsim"] = True
        except OSError:
            pass
    return out


def probe_once(log_cache):
    import demoview      # its status parser; imported here, so the laptop side needs less
    demo_sock = os.path.join(DEMO_DIR, "ctl.sock")
    status, source = None, None
    for sock, name in ((demo_sock, "demo bench"), (SERVICE_SOCK, "carwatch.service")):
        if os.path.exists(sock):
            status = demoview.ask_status(sock)
            if status is not None:
                source = name
                break
    log_dir = os.path.join(DEMO_DIR, "log") if source != "carwatch.service" else SERVICE_LOG
    if log_cache.get("log") is None or log_cache["log"].path != log_dir:
        log_cache["log"] = Log(log_dir)
    log = log_cache["log"]
    log.poll()
    temp = read_text("/sys/class/thermal/thermal_zone0/temp")
    nm = run(["nmcli", "-t", "-f", "NAME,DEVICE", "con", "show", "--active"]) or ""
    uptime = read_text("/proc/uptime")
    return {"t": time.time(), "uptime_s": float(uptime.split()[0]) if uptime else None,
            "status": status, "source": source,
            "clock_state": read_text(CLOCK_STATE), "rtc": rtc_now(),
            "throttled": decode_throttled(run(["vcgencmd", "get_throttled"])),
            "temp_c": int(temp) / 1000 if temp and temp.lstrip("-").isdigit() else None,
            "gpio": gpio_holders(run(["gpioinfo"])),
            "log": log.summary(), "bench": bench_lines(DEMO_DIR),
            "wifi": {"active": [r.split(":")[0] for r in nm.splitlines()
                                if r.endswith(":wlan0")],
                     "neighbors": neighbors(run(["ip", "-4", "neigh", "show", "dev",
                                                   "wlan0"]))},
            "statusd": statusd_answers()}


def probe(every):
    cache = {}
    while True:
        try:
            line = json.dumps(probe_once(cache))
        except Exception as e:      # one bad read must not end the stream
            line = json.dumps({"t": time.time(), "probe_error": repr(e)})
        try:
            print(line, flush=True)
        except BrokenPipeError:       # the laptop hung up: nothing left to do
            return
        time.sleep(every)


# --- the panel -------------------------------------------------------------------------

C = {"ok": "1;32", "warn": "1;33", "bad": "1;31", "dim": "2", "head": "1;36"}


def paint(text, kind, color=True):
    return f"\033[{C[kind]}m{text}\033[0m" if color and kind else text


def clock_line(d):
    """(text, kind) for the clock: the boot verdict against the module now."""
    state = d.get("clock_state") or "no clock verdict (carwatch-clock.service not run)"
    trusted = state.startswith("trusted=1")
    rtc = d.get("rtc") or {}
    if trusted and not rtc.get("ok"):
        return (f"TIME TRUSTED (set from the clock module at boot), BUT THE CLOCK MODULE "
                f"IS NOT ANSWERING NOW: {rtc.get('why', '?')}", "bad")
    if not trusted:
        return (f"time NOT trusted this boot ({state}); clock module now: "
                f"{rtc.get('time') if rtc.get('ok') else rtc.get('why', '?')}", "warn")
    return f"time trusted ({state}); clock module answering: {rtc['time']} UTC", "ok"


def power_line(d):
    th = d.get("throttled")
    temp = d.get("temp_c")
    t = f", SoC {temp:.1f} C" if temp is not None else ""
    if th is None:
        return f"vcgencmd: no answer{t}", "warn"
    if th["now"]:
        return f"NOW: {', '.join(th['now']).upper()} ({th['raw']}){t}", "bad"
    if th["since_boot"]:
        return f"ok now; since boot: {', '.join(th['since_boot'])} ({th['raw']}){t}", "warn"
    return f"no under-voltage or throttling ({th['raw']}){t}", "ok"


def size(n):
    if n is None:
        return "?"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def render(d, mac_now, down_since=None, color=True):
    """The panel's lines from the last probe line d (None before the first)."""
    p = lambda text, kind: paint(text, kind, color)    # noqa: E731
    head = f"carwatch demo check   {dt.datetime.fromtimestamp(mac_now):%H:%M:%S}"
    out = [p(head, "head")]
    if down_since is not None:
        out.append(p(f"PI UNREACHABLE since {dt.datetime.fromtimestamp(down_since):%H:%M:%S}"
                     f" ({mac_now - down_since:.0f} s): power cut or booting; retrying. "
                     "Below: the last reading.", "bad"))
    if not d:
        out.append(p("no reading from the Pi yet", "warn"))
        return out
    if "probe_error" in d:
        out.append(p(f"the probe failed one read: {d['probe_error']}", "warn"))
        return out
    offset = d.get("offset", d["t"] - mac_now)
    out.append(p(f"Pi minus laptop {offset:+.1f} s, Pi up "
                 f"{(d.get('uptime_s') or 0) / 60:.0f} min", "dim"))

    out.append(p("PROCESSES", "head"))
    st = d.get("status")
    if st is None:
        out.append(p("  no supervisor answers (neither the demo bench nor "
                     "carwatch.service)", "bad"))
    else:
        out.append(p(f"  answering: {d.get('source')}", "dim"))
        for pr in st.get("proc", []):
            kind = "ok" if pr.get("state") == "up" else "bad"
            out.append(p(f"  {pr.get('name', '?'):<10} {pr.get('state', '?'):<10} "
                         f"pid {pr.get('pid', '?'):<6} up {pr.get('uptime_s', '?'):>5} s  "
                         f"restarts {pr.get('restarts', '?'):<3} rss {pr.get('rss_kb', '?')} kB"
                         f"  cpu {pr.get('cpu_pct', '?')}%", kind))
        box = st.get("box", {})
        ring = st.get("ring", {})
        mix = st.get("srcmix", {})
        out.append(p(f"  box {box.get('state', '?')}, dongle {box.get('dongle', '?')}, "
                     f"ring {ring.get('depth', '?')}/{ring.get('capacity', '?')}, "
                     f"samples live={mix.get('live', '?')} replay={mix.get('replay', '?')} "
                     f"synth={mix.get('synth', '?')}",
                     "ok" if box.get("state") == "running" else "warn"))
    b = d.get("bench", {})
    sim = ("obdsim running" if b.get("obdsim") else "obdsim not running") + \
        (", ADAPTER SILENCED" if b.get("silent") else "") + \
        (", MAF DROPPED (NO DATA)" if b.get("dropping") else "")
    out.append(p(f"  {sim}", "warn" if b.get("silent") or b.get("dropping") else "dim"))

    out.append(p("CLOCK AND POWER", "head"))
    out.append(p("  " + clock_line(d)[0], clock_line(d)[1]))
    out.append(p("  " + power_line(d)[0], power_line(d)[1]))

    out.append(p("LIGHT", "head"))
    light = (st or {}).get("box", {}).get("light", "?")
    held = ", ".join(f"GPIO{n} {'held by ' + c if c else 'NOT HELD'}"
                     for n, c in (d.get("gpio") or {}).items())
    out.append(p(f"  driving {light}; {held}", "ok" if "NOT HELD" not in held else "warn"))
    out.append(p("  (a bare LED cannot be sensed: whether it is plugged in is not known)",
                 "dim"))

    out.append(p("STORAGE AND RECOVERY", "head"))
    lg = d.get("log", {})
    out.append(p(f"  {lg.get('dir')}: {lg.get('segments')} segments, "
                 f"{size(lg.get('bytes'))}, SD free {size(lg.get('free'))}", "dim"))
    out.append(p(f"  {lg.get('samples', 0):,} samples committed, "
                 f"{lg.get('rate', 0):.1f} per second now, {lg.get('boots', 0)} sessions",
                 "ok" if lg.get("rate") else "warn"))
    lb = lg.get("last_boot")
    if lb:
        out.append(p(f"  last session began {lb['prev_end']}: cut {lb['cut']} bytes, "
                     f"lost {lb['lost']} samples",
                     "ok" if lb["prev_end"] != "recovered" or lb["lost"] < 100 else "warn"))

    out.append(p("WI-FI", "head"))
    w = d.get("wifi", {})
    ap = "carwatch-ap" in w.get("active", [])
    out.append(p(f"  wlan0: {', '.join(w.get('active', [])) or 'no connection'}"
                 f"{' (the access point)' if ap else ''}; {w.get('neighbors', 0)} devices "
                 "seen lately", "ok" if ap else "warn"))
    sd = d.get("statusd")
    out.append(p(f"  phone page: /api/status answers on {sd}" if sd
                 else "  phone page: /api/status does not answer", "ok" if sd else "bad"))

    out.append(p("FAULTS", "head"))
    for a in lg.get("alerts", []):
        out.append(p(f"  OPEN ALERT {a}", "bad"))
    for f in lg.get("faults", []) or []:
        out.append(p(f"  {dt.datetime.fromtimestamp(f['t']):%H:%M:%S} {f['code']:<13} "
                     f"{f['text'][:90]}", "warn"))
    if not lg.get("faults") and not lg.get("alerts"):
        out.append(p("  none in this log", "dim"))
    for e in b.get("errors", []):
        out.append(p(f"  {e}", "bad"))
    return out


def watch(host, every, remote_repo):
    cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=4",
           "-o", "ServerAliveInterval=2", "-o", "ServerAliveCountMax=2", host,
           f"cd {remote_repo} && exec python3 -u tools/democheck.py --probe --every {every}"]
    last, down_since = None, None
    color = sys.stdout.isatty()

    def draw():
        sys.stdout.write("\033[H\033[2J" + "\n".join(render(last, time.time(), down_since,
                                                            color)) + "\n")
        sys.stdout.flush()

    while True:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True)
        try:
            while True:
                ready, _, _ = select.select([proc.stdout], [], [], every * 3)
                if not ready:
                    break                       # no line for three ticks: the Pi is gone
                line = proc.stdout.readline()
                if not line:
                    break
                try:
                    last = json.loads(line)
                except ValueError:
                    continue
                last["offset"] = last.get("t", time.time()) - time.time()
                down_since = None
                draw()
        finally:
            proc.kill()
            proc.wait()
        if down_since is None:
            down_since = time.time()
        draw()
        time.sleep(every)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("host", nargs="?", default="camden@raspberrypi.local")
    ap.add_argument("--probe", action="store_true", help="on the Pi: stream readings")
    ap.add_argument("--every", type=float, default=EVERY_S)
    ap.add_argument("--repo", default="carwatch", help="the checkout on the Pi")
    args = ap.parse_args(argv)
    try:
        if args.probe:
            probe(args.every)
        else:
            watch(args.host, args.every, args.repo)
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
