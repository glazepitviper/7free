#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Sum up recorded runs: which requests were answered, and with what. See docs/VALIDATION.md.

    python3 check_log.py logs/RUN/raw.log [more raw.log files]

It decodes the raw bytes again with the current pids.json, so an old run can be checked
against a new formula. It reads files only and never opens a serial port.
"""
import statistics
import sys

import sevenfree as sf

# Worked out from two readings of the same cycle, so there is nothing to request.
DERIVED = (("boost", "map", "baro"), ("exhaust_gauge", "ebp", "baro"),
           ("exhaust_minus_boost", "ebp", "map"))


def exchanges(path):
    """Yield (command, reply or None if it never finished, seconds)."""
    command, reply, begun, returned = b"", b"", 0.0, False
    with open(path, encoding="ascii") as file:
        for line in file:
            stamp, way, rest = line.rstrip("\n").split(" ", 2)
            if way == ">":
                data = bytes.fromhex(rest)
                if data == b"\r":
                    returned = True
                    continue
                if command:
                    yield command.decode("ascii"), None, 0.0
                command, reply, begun, returned = data, b"", float(stamp), False
            elif way == "<" and returned:
                reply += bytes.fromhex(rest)
                if reply.endswith(b">"):
                    yield (command.decode("ascii"),
                           reply[:-1].decode("ascii", "replace"),
                           float(stamp) - begun)
                    command, returned = b"", False
    if command:
        yield command.decode("ascii"), None, 0.0


class Tally:
    def __init__(self):
        self.asked = self.silent = self.cut = 0
        self.values, self.times, self.bad = [], [], []

    def add(self, spec, reply, seconds):
        """Count one exchange. Return its value, if it has a good one."""
        self.asked += 1
        if reply is None:
            self.cut += 1
            return None
        self.times.append(seconds)
        try:
            value = sf.decode(spec, reply)
        except ValueError as error:
            self.bad.append(f"{error}: {' / '.join(sf.split_lines(reply))}")
            return None
        if value is None:
            self.silent += 1
        else:
            self.values.append(value)
        return value


def spread(values):
    if not values:
        return f"{'-':>9} {'-':>9} {'-':>9}"
    return " ".join(f"{n:9.2f}" for n in (min(values), statistics.median(values),
                                          max(values)))


def check(paths):
    specs = {spec.command: spec for spec, _ in sf.load_library().values()}
    specs["ATRV"] = sf.BATTERY
    tallies, derived = {}, {name: [] for name, _, _ in DERIVED}
    for path in paths:
        latest = {}
        for command, reply, seconds in exchanges(path):
            spec = specs.get(command)
            if spec is None:  # adapter setup
                continue
            if spec is sf.BATTERY:  # always first, so a new cycle begins
                latest = {}
            tally = tallies.setdefault(spec.name, Tally())
            latest[spec.name] = tally.add(spec, reply, seconds)
            for name, high, low in DERIVED:
                if (spec.name in (high, low) and latest.get(high) is not None
                        and latest.get(low) is not None):
                    derived[name].append(latest[high] - latest[low])
    return specs, tallies, derived


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    try:
        specs, tallies, derived = check(sys.argv[1:])
    except (OSError, ValueError, sf.LibraryError) as error:
        sys.exit(f"Cannot read that: {error}")
    print(f"{'name':20} {'asked':>6} {'good':>6} {'silent':>6} {'bad':>5} {'cut':>4} "
          f"{'min':>9} {'median':>9} {'max':>9} {'ms':>5}  unit")
    units = {spec.name: spec.unit for spec in specs.values()}
    for name, tally in tallies.items():
        ms = statistics.median(tally.times) * 1000 if tally.times else 0
        print(f"{name:20} {tally.asked:6} {len(tally.values):6} {tally.silent:6} "
              f"{len(tally.bad):5} {tally.cut:4} {spread(tally.values)} {ms:5.0f}  "
              f"{units[name]}")
    for name, values in derived.items():
        if values:
            print(f"{name:20} {'worked out':>14} {'':15} {spread(values)} {'':5}  psi")
    for name, tally in tallies.items():
        if tally.bad:
            print(f"\n{name}: first bad reply: {tally.bad[0]}")


if __name__ == "__main__":
    main()
