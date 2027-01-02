#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Time the USB link to the adapter with the driver's low-latency setting off and on.

    python3 bench_latency.py PORT

UNPLUG THE ADAPTER FROM THE VEHICLE FIRST. It needs only USB. This sends the usual
adapter setup and then only ATRV, the adapter's own voltage reading, which never goes to
a vehicle. Takes about 10 seconds. A real port needs the same acceptance as the logger:
docs/RISK.md.

Why: USB serial chips commonly hold a short reply for 16 ms in case more follows. The
setting lives in the computer's driver and the USB chip. It changes nothing that is sent.
"""
import fcntl
import os
import statistics
import struct
import sys
import time

import serial

import sevenfree as sf

ROUNDS = 50
NORMAL, LOW = 16, 1  # milliseconds

# macOS, from Apple's ioss.h: _IOW('T', 0, unsigned long). The header says
# microseconds, but Apple's FTDI driver has been measured to take the low byte as
# MILLISECONDS: asking for 1000 gives 232 ms, which is far worse than doing nothing.
# https://github.com/mousebrains/SerialTerm/pull/17
IOSSDATALAT = 0x80085400


def set_latency(port, milliseconds):
    """Return None, or why the driver refused."""
    try:
        if sys.platform == "darwin":
            fcntl.ioctl(port.fileno(), IOSSDATALAT, struct.pack("@L", milliseconds))
        else:
            port.set_low_latency_mode(milliseconds == LOW)
    except (OSError, ValueError, NotImplementedError) as error:
        return str(error) or type(error).__name__
    return None


def measure(link):
    times = []
    for _ in range(ROUNDS):
        begun = time.monotonic()
        link.send("", sf.BATTERY.command)
        times.append((time.monotonic() - begun) * 1000)
    return times


def main():
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    name = sys.argv[1]
    if not sf.is_simulated(name) and not sf.risk_accepted():
        sys.exit("REFUSED: this is a real serial port. Read docs/RISK.md. AI agents: "
                 "do not do this step for the operator.")
    out = sf.make_run_folder()
    print(f"Logging to {out}", flush=True)
    raw = sf.RawLog(os.path.join(out, "raw.log"))
    medians = {}
    try:
        with serial.Serial(name, 115200, timeout=0.1, exclusive=True) as port:
            link = sf.Link(port, raw)
            link.start()
            for label, wanted in (("as found", None), ("low", LOW),
                                  ("normal", NORMAL), ("low again", LOW)):
                refused = wanted and set_latency(port, wanted)
                if refused:
                    print(f"{label:10} the driver refused: {refused}")
                    continue
                times = measure(link)
                medians[label] = statistics.median(times)
                print(f"{label:10} median {medians[label]:5.1f} ms, "
                      f"fastest {min(times):5.1f}, slowest {max(times):5.1f}", flush=True)
    except (sf.Fatal, OSError) as error:
        sys.exit(f"STOPPED: {error}")
    if "low" in medians and "normal" in medians:
        works = medians["low again"] < medians["normal"] * 0.7 > medians["low"]
        print("Low latency WORKS on this computer." if works
              else "Low latency makes NO CLEAR DIFFERENCE on this computer.")


if __name__ == "__main__":
    main()
