"""Keep a network printer active by asking for its status over IPP, and log when it drops off the network or returns.

Get-Printer-Attributes is a read-only request: it never prints, feeds paper or uses ink.
"""
import http.client
import os
import struct
import time
from pathlib import Path

HOST = os.environ["PRINTER_HOST"]
INTERVAL = float(os.environ["INTERVAL_SECONDS"])
LAST_ANSWER = Path(os.environ.get("LAST_ANSWER_FILE", "/tmp/last-answer"))  # its age is the container healthcheck

IPP_PORT = 631
IPP_PATH = "/ipp/print"
TIMEOUT = 10  # the printer takes over 2 s to answer while it prints
MISSES_UNTIL_OFFLINE = 3
SUMMARY_PERIOD = 3600

GET_PRINTER_ATTRIBUTES = 0x000B
OPERATION_ATTRIBUTES, END_OF_ATTRIBUTES = 0x01, 0x03
FIRST_VALUE_TAG = 0x10
KEYWORD, URI, CHARSET, LANGUAGE = 0x44, 0x45, 0x47, 0x48


class IppError(Exception):
    pass


def encode(tag, name, value):
    return struct.pack(">BH", tag, len(name)) + name.encode() + struct.pack(">H", len(value)) + value.encode()


REQUEST = (
    struct.pack(">BBHIB", 2, 0, GET_PRINTER_ATTRIBUTES, 1, OPERATION_ATTRIBUTES)
    + encode(CHARSET, "attributes-charset", "utf-8")
    + encode(LANGUAGE, "attributes-natural-language", "en")
    + encode(URI, "printer-uri", f"ipp://{HOST}:{IPP_PORT}{IPP_PATH}")
    + encode(KEYWORD, "requested-attributes", "printer-up-time")
    + bytes([END_OF_ATTRIBUTES])
)


def decode_integer(message, wanted):
    """Return the integer attribute `wanted` of an IPP response."""
    pos = 8
    while pos < len(message) and message[pos] != END_OF_ATTRIBUTES:
        if message[pos] < FIRST_VALUE_TAG:
            pos += 1
            continue
        name_end = pos + 3 + int.from_bytes(message[pos + 1:pos + 3], "big")
        value_end = name_end + 2 + int.from_bytes(message[name_end:name_end + 2], "big")
        if message[pos + 3:name_end] == wanted.encode():
            return int.from_bytes(message[name_end + 2:value_end], "big")
        pos = value_end
    raise IppError(f"no {wanted} in the answer")


def read_uptime():
    """Ask the printer how many seconds ago it was powered on."""
    connection = http.client.HTTPConnection(HOST, IPP_PORT, timeout=TIMEOUT)
    try:
        connection.request("POST", IPP_PATH, REQUEST, {"Content-Type": "application/ipp"})
        response = connection.getresponse()
        message = response.read()
    finally:
        connection.close()
    if response.status != 200:
        raise IppError(f"HTTP {response.status}")
    return decode_integer(message, "printer-up-time")


def log(text):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), text, flush=True)


class Monitor:
    """Tracks whether the printer is online and logs the changes."""

    def __init__(self, now):
        self.online = None
        self.misses = 0
        self.last_answer = now
        self.reset_summary(now)

    def reset_summary(self, now):
        self.summary_start = now
        self.answered = self.missed = 0
        self.slowest = 0.0

    def answer(self, now, uptime, took):
        if not self.online:
            self.log_return(now - self.last_answer, uptime)
        self.online = True
        self.misses = 0
        self.last_answer = now
        self.answered += 1
        self.slowest = max(self.slowest, took)

    def log_return(self, away, uptime):
        if self.online is None:
            log(f"online, up {uptime} s")
        else:
            cause = "after a power cycle" if uptime < away else "without a power cycle"
            log(f"back online {cause}, away {away:.0f} s")

    def miss(self, now, error):
        self.misses += 1
        self.missed += 1
        if self.misses == MISSES_UNTIL_OFFLINE:
            log(f"OFFLINE, no answer for {now - self.last_answer:.0f} s: {type(error).__name__}: {error}")
            self.online = False

    def summarise(self, now):
        if now - self.summary_start >= SUMMARY_PERIOD:
            log(f"last hour: {self.answered} answered, {self.missed} missed, slowest {self.slowest:.1f} s")
            self.reset_summary(now)


def main():
    log(f"asking {HOST} for its status every {INTERVAL:g} s")
    monitor = Monitor(time.monotonic())
    while True:
        start = time.monotonic()
        try:
            uptime = read_uptime()
        except (OSError, http.client.HTTPException, IppError) as error:
            monitor.miss(time.monotonic(), error)
        else:
            now = time.monotonic()
            monitor.answer(now, uptime, now - start)
            LAST_ANSWER.touch()
        monitor.summarise(time.monotonic())
        time.sleep(max(0, start + INTERVAL - time.monotonic()))


if __name__ == "__main__":
    main()
