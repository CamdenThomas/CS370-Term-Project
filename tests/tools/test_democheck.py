"""democheck: the probe's decoders and the panel, without a Pi."""
# cspell:words democheck GPIOINFO lladdr
import os
import tempfile
import unittest

import democheck

GPIOINFO = """\
gpiochip0 - 58 lines:
	line  16:	"GPIO16"        	input
	line  17:	"GPIO17"        	output consumer="carwatch"
	line  27:	"GPIO27"        	output
"""

HEALTHY = {
    "t": 1000.0, "uptime_s": 600, "source": "demo bench",
    "status": {"proc": [{"name": "obdd", "state": "up", "pid": "412", "uptime_s": "40",
                         "restarts": "1", "rss_kb": "2140", "cpu_pct": "1.8"}],
               "box": {"state": "running", "light": "green_pulse", "dongle": "up"},
               "ring": {"depth": "3", "capacity": "4096"},
               "srcmix": {"live": "0", "replay": "500", "synth": "0"}},
    "clock_state": "trusted=1 source=rtc time=2026-12-14T18:00:00Z",
    "rtc": {"ok": True, "time": "18:10:00"},
    "throttled": {"raw": "0x0", "now": [], "since_boot": []}, "temp_c": 48.2,
    "gpio": {17: "carwatch", 27: "carwatch"},
    "log": {"dir": "/var/lib/carwatch/demo/log", "segments": 1, "bytes": 2048,
            "free": 10 << 30, "samples": 5000, "rate": 23.1, "boots": 2,
            "last_boot": {"boot": 2, "prev_end": "recovered", "cut": 312, "lost": 7},
            "faults": [], "alerts": []},
    "bench": {"errors": [], "silent": False, "dropping": False, "obdsim": True},
    "wifi": {"active": ["carwatch-ap"], "neighbors": 2}, "statusd": "192.168.4.1:8080",
}


class Decoders(unittest.TestCase):
    def test_throttled_bits(self):
        self.assertEqual(democheck.decode_throttled("throttled=0x0"),
                         {"raw": "0x0", "now": [], "since_boot": []})
        d = democheck.decode_throttled("throttled=0x50005")
        self.assertEqual(d["now"], ["under-voltage", "throttled"])
        self.assertEqual(d["since_boot"], ["under-voltage", "throttled"])
        self.assertIsNone(democheck.decode_throttled(None))

    def test_gpio_holders(self):
        self.assertEqual(democheck.gpio_holders(GPIOINFO), {17: "carwatch", 27: None})

    def test_neighbors_count_only_live_entries(self):
        text = ("192.168.4.20 lladdr aa:bb REACHABLE\n192.168.4.21 lladdr cc:dd STALE\n"
                "192.168.4.22 FAILED\n")
        self.assertEqual(democheck.neighbors(text), 2)

    def test_rtc_missing_or_unreadable(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(democheck.rtc_now(os.path.join(d, "none"))["ok"])
            self.assertFalse(democheck.rtc_now(d)["ok"])     # a read that fails
            path = os.path.join(d, "time")
            with open(path, "w") as f:
                f.write("18:28:19\n")
            self.assertEqual(democheck.rtc_now(path), {"ok": True, "time": "18:28:19"})


class LogCounts(unittest.TestCase):
    def test_an_alert_from_an_earlier_boot_is_not_open(self):
        import struct
        import cwlog
        with tempfile.TemporaryDirectory() as d:
            w = cwlog.Writer(os.path.join(d, "log-0000000000000000.cwr"))
            boot = (cwlog.BOOT, struct.pack("<B3sII", 2, b"", 0, 0))
            w.batch([boot, cwlog.ev(cwlog.EV_ANA_ALERT, "area=sensor pid=0F score=100"),
                     cwlog.sample(0x0C, 1.0)], boot=1)
            log = democheck.Log(d)
            log.poll()
            self.assertEqual(len(log.summary()["alerts"]), 1)
            w.batch([(cwlog.BOOT, struct.pack("<B3sII", 0, b"", 0, 0))], boot=2)
            log.poll()
            s = log.summary()
        self.assertEqual(s["alerts"], [])
        self.assertEqual((s["samples"], s["boots"], s["segments"]), (1, 2, 1))
        self.assertEqual(s["faults"][0]["code"], "alert")


class Panel(unittest.TestCase):
    def text(self, d, down=None):
        return "\n".join(democheck.render(d, 1001.0, down, color=False))

    def test_a_healthy_box(self):
        t = self.text(HEALTHY)
        self.assertIn("time trusted", t)
        self.assertIn("no under-voltage", t)
        self.assertIn("driving green_pulse; GPIO17 held by carwatch", t)
        self.assertIn("cannot be sensed", t)
        self.assertIn("cut 312 bytes, lost 7 samples", t)
        self.assertIn("(the access point)", t)
        self.assertIn("/api/status answers on 192.168.4.1:8080", t)
        self.assertNotIn("UNREACHABLE", t)

    def test_the_clock_module_pulled_after_the_boot(self):
        d = dict(HEALTHY, rtc={"ok": False, "why": "Input/output error"})
        self.assertIn("TIME TRUSTED (set from the clock module at boot), BUT THE CLOCK "
                      "MODULE IS NOT ANSWERING NOW: Input/output error", self.text(d))

    def test_under_voltage_now(self):
        d = dict(HEALTHY, throttled=democheck.decode_throttled("throttled=0x50005"))
        self.assertIn("NOW: UNDER-VOLTAGE, THROTTLED", self.text(d))

    def test_faults_silence_and_a_dead_page(self):
        d = dict(HEALTHY, statusd=None,
                 bench={"errors": ["x ERROR statusd bind failed"], "silent": True,
                        "dropping": True, "obdsim": True},
                 log=dict(HEALTHY["log"], alerts=["area=airfuel pid=- score=5.3"],
                          faults=[{"t": 990.0, "code": "child_exit",
                                   "text": "name=obdd signal=9"}]))
        t = self.text(d)
        self.assertIn("ADAPTER SILENCED, MAF DROPPED", t)
        self.assertIn("does not answer", t)
        self.assertIn("OPEN ALERT area=airfuel", t)
        self.assertIn("child_exit", t)
        self.assertIn("statusd bind failed", t)

    def test_the_pi_gone(self):
        t = self.text(HEALTHY, down=990.0)
        self.assertIn("PI UNREACHABLE since", t)
        self.assertIn("(11 s)", t)
        self.assertIn("no reading from the Pi yet", self.text(None))

    def test_no_supervisor(self):
        self.assertIn("no supervisor answers", self.text(dict(HEALTHY, status=None)))


if __name__ == "__main__":
    unittest.main()
