import os
import struct
import unittest
from unittest.mock import patch

os.environ.update(PRINTER_HOST="printer.test", INTERVAL_SECONDS="30")
import keepalive

INTEGER, PRINTER_ATTRIBUTES = 0x21, 0x04


def ipp_response(uptime):
    name = b"printer-up-time"
    return (
        struct.pack(">BBHIB", 2, 0, 0, 1, keepalive.OPERATION_ATTRIBUTES)
        + keepalive.encode(keepalive.CHARSET, "attributes-charset", "utf-8")
        + struct.pack(">BBH", PRINTER_ATTRIBUTES, INTEGER, len(name)) + name + struct.pack(">Hi", 4, uptime)
        + bytes([keepalive.END_OF_ATTRIBUTES])
    )


class DecodeTest(unittest.TestCase):
    def test_reads_the_wanted_attribute(self):
        self.assertEqual(keepalive.decode_integer(ipp_response(340), "printer-up-time"), 340)

    def test_truncated_answer_is_an_error(self):
        with self.assertRaises(keepalive.IppError):
            keepalive.decode_integer(ipp_response(340)[:20], "printer-up-time")


class MonitorTest(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(keepalive, "log")
        self.log = patcher.start()
        self.addCleanup(patcher.stop)
        self.monitor = keepalive.Monitor(now=0)
        self.monitor.answer(now=0, uptime=500, took=0.1)

    def miss(self, *times):
        for now in times:
            self.monitor.miss(now, TimeoutError("timed out"))

    def last_log(self):
        return self.log.call_args.args[0]

    def test_goes_offline_on_the_third_miss(self):
        self.miss(30, 60)
        self.assertTrue(self.monitor.online)
        self.miss(90)
        self.assertFalse(self.monitor.online)
        self.assertEqual(self.last_log(), "OFFLINE, no answer for 90 s: TimeoutError: timed out")

    def test_an_answer_clears_the_misses(self):
        self.miss(30, 60)
        self.monitor.answer(now=90, uptime=590, took=0.1)
        self.miss(120, 150)
        self.assertTrue(self.monitor.online)

    def test_return_without_a_power_cycle(self):
        self.miss(30, 60, 90)
        self.monitor.answer(now=120, uptime=620, took=0.1)
        self.assertEqual(self.last_log(), "back online without a power cycle, away 120 s")

    def test_return_after_a_power_cycle(self):
        self.miss(30, 60, 90)
        self.monitor.answer(now=120, uptime=15, took=0.1)
        self.assertEqual(self.last_log(), "back online after a power cycle, away 120 s")


if __name__ == "__main__":
    unittest.main()
