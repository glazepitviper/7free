#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Work out from engine speed when the engine starts and stops. See docs/ENGINE.md.

This never touches the serial port. The logger feeds it readings as they arrive.
To apply it to an earlier run, for example after changing a threshold:

    python3 engine.py logs/RUN/readings.csv
"""
import csv
import sys

# Guesses, until there is data from a truck.
RUNNING_RPM = 400  # at or above this it runs by itself; below, a starter turns it
CONFIRM = 3        # readings in a row needed to believe a change

COLUMNS = ("logged_s", "since_s", "event", "state", "rpm", "battery")

# (last known state, new state): what must have happened in between.
EVENTS = {
    ("off", "cranking"): "cranking",
    ("off", "running"): "started",
    ("cranking", "running"): "started",
    ("cranking", "off"): "no_start",
    ("running", "off"): "stopped",
}


class Engine:
    """States: unknown, off (0 rpm, and the PCM answers), cranking, running."""

    def __init__(self):
        self.state = "unknown"
        self.known = None    # the last state other than unknown
        self.wanted = None   # a change that is not confirmed yet
        self.since = 0.0     # when that change was first seen
        self.count = 0
        self.battery = ""

    def look(self, value, status):
        """The state that one reading of engine speed points to."""
        if status != "good":
            return "unknown"  # key off, or a lost connection: cannot tell
        rpm = float(value)
        if rpm == 0:
            return "off"
        if rpm >= RUNNING_RPM:
            return "running"
        # Turning slowly. After running, that is an engine slowing down.
        return "cranking" if self.known in ("off", "cranking") else self.state

    def feed(self, name, value, status, now):
        """Take one reading. Return a row for events.csv if the state changed."""
        if name == "battery":
            self.battery = value if status == "good" else ""
        if name != "rpm":
            return None
        seen = self.look(value, status)
        if seen == self.state:
            self.wanted = None
            return None
        if seen != self.wanted:
            self.wanted, self.since, self.count = seen, now, 0
        self.count += 1
        # Cranking is short, so one reading is enough.
        if self.count < CONFIRM and seen != "cranking":
            return None
        if seen == "unknown":
            event = "no_reply"
        else:
            event = EVENTS.get((self.known, seen), "seen")
            self.known = seen
        self.state, self.wanted = seen, None
        return (f"{now:.6f}", f"{self.since:.6f}", event, seen,
                float(value) if status == "good" else "", self.battery)


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: engine.py logs/RUN/readings.csv")
    engine = Engine()
    table = csv.writer(sys.stdout, lineterminator="\n")
    table.writerow(COLUMNS)
    with open(sys.argv[1], newline="", encoding="ascii") as file:
        for row in csv.DictReader(file):
            if row["status"] is None:
                break  # the last line was cut short
            event = engine.feed(row["name"], row["value"], row["status"],
                                float(row["logged_s"]))
            if event:
                table.writerow(event)


if __name__ == "__main__":
    main()
