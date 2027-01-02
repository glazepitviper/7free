#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""A fake adapter on a pseudo-terminal. It replays a raw log.

For each ">" line it waits for exactly those bytes. For each "<" line it
answers with the original delay. A "~" line pulls the plug.

Run by hand:  python tests/fake_adapter.py [raw.log]
With no file it plays SYNTHETIC (invented) data.
"""
import os
import select
import sys
import threading
import time
import tty

# SYNTHETIC: invented replies. They have never been seen on a truck.
SYNTHETIC = {
    "ATRV": "12.6V",
    "2211B3": "08",      # gear 4
    "2211B8": "0014",    # slip 5 rpm
    "2211B0": "FF",      # TCC command 100 %
    "221674": "05A0",    # trans 180 F
    "221310": "32C8",    # oil 90 C
    "221446": "036D",    # ICP 499.89 psi
    "221434": "1A",      # IPR 10.156 %
    "221440": "0196",    # MAP 14.718 psi
    "221442": "0196",
    "221445": "0198",    # EBP 14.79 psi
    "010C": "1DB0",      # 1900 rpm
    "010D": "50",        # 80 km/h
    "0111": "80",        # pedal 50.196 %
    "010F": "32",        # intake air 50 F
    "221410": "00FA",    # pulse width 2 ms
    "221412": "0140",    # fuel 20 mg
    "221411": "0190",    # fuel 25 mm3
    "2216E0": "46",      # manifold air 86 F
    "221172": "E0",      # 14 V
    "221139": "7E",      # coolant, raw 126
    "221340": "0123",    # pedal sensor, raw 291
    "2211BD": "4000",    # trans, older trucks, 153.998 F
    "22114A": "8000",    # intake air, older trucks, 90.448 F
    "2216C1": "80",      # fuel level 50.196 %
    "2211B5": "1F40",    # output shaft 2000 rpm
    "2211C0": "33",      # line pressure command 20 %
    "2209D4": "80",      # pedal, Ford request, 50.196 %
}
SETUP = {"ATZ": "\rELM327 v1.5", "ATM0": "OK", "ATTP1": "OK", "ATH1": "OK",
         "ATSHC410F1": "OK"}


def header_for(command):
    """The adapter command that sets the header this request needs."""
    return "ATSH616AF1" if command.startswith("01") else "ATSHC410F1"


def crc(data):
    """J1850 checksum by polynomial division (deliberately not the logger's)."""
    value = int.from_bytes(data, "big") << 8
    bits = len(data) * 8 + 8
    value ^= 0xFF << (bits - 8)
    for shift in range(bits - 9, -1, -1):
        if value >> (shift + 8) & 1:
            value ^= 0x11D << shift
    return value ^ 0xFF


def frame(request, data, header=None):
    if request.startswith("01"):
        start = (header or "416B10") + "41"
    else:
        start = (header or "C4F110") + "62"
    body = bytes.fromhex(start + request[2:] + data)
    return (body + bytes([crc(body)])).hex(" ").upper()


def exchange(command, answer, delay=0.01):
    """One full command as log events: (delay, direction, bytes)."""
    sent = command.encode()
    return [(0, ">", sent), (0.001, "<", sent), (0, ">", b"\r"),
            (delay, "<", b"\r" + answer.encode() + b"\r\r>")]


def answer_for(command):
    data = SYNTHETIC[command]
    return data if command == "ATRV" else frame(command, data)


def synthetic(cycles=1, changes=None):
    """SYNTHETIC session. changes maps (cycle, command) to other events."""
    events = [event for c, a in SETUP.items() for event in exchange(c, a)]
    header = "ATSHC410F1"
    for cycle in range(cycles):
        for command in SYNTHETIC:
            if command != "ATRV" and header_for(command) != header:
                header = header_for(command)
                events += exchange(header, "OK")
            normal = exchange(command, answer_for(command))
            events += (changes or {}).get((cycle, command), normal)
    return events


def load(path):
    """Read a raw log into events, keeping the original gaps."""
    events, previous = [], None
    with open(path, encoding="ascii") as file:
        for line in file:
            if line.startswith("#"):
                continue
            stamp, direction, rest = line.rstrip("\n").split(" ", 2)
            if direction not in "<>":
                continue
            gap = 0 if previous is None else float(stamp) - previous
            previous = float(stamp)
            events.append((gap, direction, bytes.fromhex(rest)))
    return events


class FakeAdapter(threading.Thread):
    def __init__(self, events):
        super().__init__(daemon=True)
        self.events = events
        self.received = b""
        self.problem = None
        self.halt = threading.Event()
        self.master, self.slave = os.openpty()
        tty.setraw(self.slave)
        self.path = os.ttyname(self.slave)

    def run(self):
        try:
            for gap, direction, data in self.events:
                if direction == "~":
                    time.sleep(gap)
                    return self.unplug()
                if direction == "<":
                    time.sleep(gap)
                    os.write(self.master, data)
                elif not self.expect(data):
                    return
            self.expect(None)
        except OSError as error:
            self.problem = f"port error: {error}"

    def expect(self, wanted):
        """Collect bytes until they match, differ, or we are told to stop."""
        got = b""
        while wanted is None or len(got) < len(wanted):
            if self.halt.is_set():
                return False
            if select.select([self.master], [], [], 0.02)[0]:
                size = 1024 if wanted is None else len(wanted) - len(got)
                chunk = os.read(self.master, size)
                self.received += chunk
                got += chunk
        if got != wanted:
            self.problem = f"expected {wanted!r}, got {got!r}"
        return got == wanted

    def unplug(self):
        master, slave, self.master, self.slave = self.master, self.slave, -1, -1
        os.close(slave)
        os.close(master)

    def stop(self):
        self.halt.set()
        self.join(5)
        if self.master >= 0:
            self.unplug()


# SYNTHETIC engine: seconds, raw 010C (None: key off, no reply), battery
ENGINE = ((5, "0000", "12.4V"), (2, "02D0", "10.6V"), (10, "0A28", "14.1V"),
          (4, "0000", "12.7V"), (5, None, "12.6V"))


class AnsweringAdapter(FakeAdapter):
    """Answers each command as it comes, in any order. SYNTHETIC values. For
    use by hand: the tests use fixed scripts, which are stricter."""

    def __init__(self, engine=False):
        super().__init__([])
        self.engine = engine  # play ENGINE over and over
        self.begun = None

    def answer_engine(self, command):
        """The answer while ENGINE plays, or None for the usual one."""
        self.begun = self.begun or time.monotonic()
        at = (time.monotonic() - self.begun) % sum(part[0] for part in ENGINE)
        for seconds, rpm, battery in ENGINE:
            if at < seconds:
                break
            at -= seconds
        if command == "ATRV":
            return battery
        if rpm is None and command[:2] in ("01", "22"):
            return "NO DATA"
        return frame(command, rpm) if command == "010C" else None

    def answer(self, command):
        if self.engine and command not in SETUP:
            special = self.answer_engine(command)
            if special:
                return special
        if command in SETUP:
            return SETUP[command]
        if command == "ATSH616AF1":
            return "OK"
        if command in SYNTHETIC:
            return answer_for(command)
        return "NO DATA" if command.startswith("22") else "?"

    def run(self):
        line = b""
        while not self.halt.is_set():
            if not select.select([self.master], [], [], 0.02)[0]:
                continue
            for byte in os.read(self.master, 1024):
                self.received += bytes([byte])
                if byte != 0x0D:
                    line += bytes([byte])
                    os.write(self.master, bytes([byte]))
                    continue
                reply = self.answer(line.decode("ascii", "replace"))
                line = b""
                time.sleep(0.01)
                os.write(self.master, f"\r{reply}\r\r>".encode())


if __name__ == "__main__":
    replay = sys.argv[1:] not in ([], ["--engine"])
    print("Replaying a log" if replay else "SYNTHETIC data")
    fake = (FakeAdapter(load(sys.argv[1])) if replay
            else AnsweringAdapter(engine=bool(sys.argv[1:])))
    print("Port:", fake.path, flush=True)
    fake.start()
    try:
        fake.join()
    except KeyboardInterrupt:
        pass
    print("Received", len(fake.received), "bytes. Problem:", fake.problem)
