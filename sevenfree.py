#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""7free: read-only OBD logger for a 2002 Ford 7.3L diesel. See docs/DESIGN.md.

Everything this program can send to a truck is in allowlist.py. Only Link.send()
writes to the port. pids.json describes requests; it cannot permit them. In
simulation any known read may be sent: see may_send().
"""
import argparse
import csv
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import namedtuple

import serial

import engine
from allowlist import ALLOWLIST, SEAL

FORD = "C410F1"     # header for Ford reads, service 22
GENERIC = "616AF1"  # header for standard OBD-II reads, service 01

# The only service 01 requests that can ever be sent: engine speed, road speed,
# intake air temperature and pedal position.
GENERIC_READS = frozenset({(GENERIC, "010C"), (GENERIC, "010D"),
                           (GENERIC, "010F"), (GENERIC, "0111")})

SETUP = ("ATZ", "ATM0", "ATTP1", "ATH1", "ATSHC410F1")

HERE = os.path.dirname(os.path.abspath(__file__))
LIBRARY = os.path.join(HERE, "pids.json")
SETS = os.path.join(HERE, "sets.json")

# Without this file only pseudo-terminals (the fake adapter) can be opened. The person
# who will use the vehicle writes it by hand, after reading docs/RISK.md. No program,
# script or AI agent may create it for them. With it, a real port can still be sent
# only what is in ALLOWLIST.
ACCEPTANCE = os.path.join(HERE, "ACCEPT_RISK.txt")
ACCEPTED = ("I have read docs/RISK.md. I accept that connecting this program to a "
            "vehicle is risky, and that the risk is mine.")

# value = raw * scale + offset. size = data bytes expected. low/high = outside
# this is not believable.
Spec = namedtuple("Spec", "name header command size scale offset unit low high")
Reading = namedtuple("Reading", "name value unit time source status")

# The adapter's own reading. It never reaches the vehicle.
BATTERY = Spec("battery", "", "ATRV", 0, 1, 0, "V", 0, 20)

ECHO_TIMEOUT = 1.0
PROMPT_TIMEOUT = 5.0
QUIET = 0.3          # silence needed before the first command
MAX_REPLY = 4096
MIN_CYCLE = 0.5      # do not poll the whole list more often than this


class Fatal(Exception):
    """Stop sending and exit."""


def fingerprint(entries):
    text = "\n".join(f"{header} {command}" for header, command in sorted(entries))
    return hashlib.sha256(text.encode()).hexdigest()


def can_only_read(header, command):
    """A fixed rule, whatever the allowlist says: our own adapter commands, or
    service 22 (read by identifier) with exactly one identifier, or one of
    GENERIC_READS."""
    if header == "":
        return command in (*SETUP, BATTERY.command, "ATSH" + GENERIC)
    if (header, command) in GENERIC_READS:
        return True
    return header == FORD and bool(re.fullmatch("22[0-9A-F]{4}", command))


def is_simulated(path):
    """True only for a pseudo-terminal. Anything unclear counts as a truck."""
    return type(path) is str and os.path.realpath(path).startswith("/dev/pts/")


def risk_accepted(path=ACCEPTANCE):
    """True only if the file holds exactly the sentence and the current list's seal.
    A changed allowlist therefore has to be accepted again."""
    try:
        with open(path, encoding="utf-8") as file:
            lines = [line.strip() for line in file if line.strip()]
    except (OSError, ValueError):
        return False
    return lines == [ACCEPTED, f"Allowlist: {SEAL}"]


def may_send(header, command, simulated):
    """A simulation takes any known read, a truck only what was approved. For
    choosing PIDs: send() makes the same checks itself."""
    return (can_only_read(header, command)
            and (simulated or (header, command) in ALLOWLIST))


def header_for(command):
    return GENERIC if command.startswith("01") else FORD


class LibraryError(Exception):
    """pids.json, sets.json or the choice of PIDs cannot be used as it is."""


def read_json(path):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("a name appears twice")
        return dict(pairs)

    with open(path, encoding="utf-8") as file:
        return json.load(file, object_pairs_hook=unique)


def load_library(path=LIBRARY):
    """Return {name: (Spec, whole entry)}. Data only: nothing here is code, and
    nothing here gives permission to send."""
    library, requests, name = {}, set(), "file"
    try:
        for name, entry in read_json(path).items():
            spec = Spec(name, header_for(entry["request"]), entry["request"],
                        entry["bytes"],
                        *(entry[key] for key in Spec._fields[4:]))
            numbers = (spec.scale, spec.offset, spec.low, spec.high)
            if not re.fullmatch("[a-z][a-z0-9_]*", name) or name == "battery":
                raise ValueError("bad name")
            if not re.fullmatch("([0-9A-F]{2})+", spec.command):
                raise ValueError("request must be pairs of 0-9 and A-F")
            if spec.command in requests:
                raise ValueError("another entry has the same request")
            if type(spec.size) is not int or not 1 <= spec.size <= 4:
                raise ValueError("bytes must be 1 to 4")
            if not all(type(n) in (int, float) and math.isfinite(n)
                       for n in numbers) or not spec.scale:
                raise ValueError("scale, offset, low and high must be numbers")
            if spec.low >= spec.high:
                raise ValueError("low must be below high")
            if not (spec.unit.isascii() and spec.unit.isprintable()):
                raise ValueError("unit must be plain text")
            requests.add(spec.command)
            library[name] = spec, entry
    except KeyError as error:
        raise LibraryError(f"pids.json: {name}: {error} is missing") from None
    except (OSError, ValueError, TypeError, AttributeError,
            OverflowError) as error:
        raise LibraryError(f"pids.json: {name}: {error}") from None
    return library


def load_set(name, path=SETS):
    """Return the PID names in one set of sets.json."""
    try:
        sets = read_json(path)
        if name not in sets:
            raise ValueError(f"no set {name!r}. There are: {', '.join(sets)}")
        names = sets[name]
        if type(names) is not list or not all(type(n) is str for n in names):
            raise ValueError(f"{name} must be a list of names")
    except (OSError, ValueError, TypeError) as error:
        raise LibraryError(f"sets.json: {error}") from None
    return names


def choose(library, names, simulated):
    """Return the Specs to read, battery first. This only narrows what may be
    sent: a name that may not be sent stops the run."""
    if not names or len(set(names)) != len(names):
        raise LibraryError("name each PID once, and at least one")
    chosen = [BATTERY]
    for name in names:
        if name == "battery":  # always read
            continue
        if name not in library:
            raise LibraryError(f"{name!r} is not in pids.json")
        spec = library[name][0]
        if not may_send(spec.header, spec.command, simulated):
            raise LibraryError(f"{name}: {spec.command} is not approved")
        chosen.append(spec)
    return chosen


class RawLog:
    """Every byte in both directions, with monotonic times. Flushed per line."""

    def __init__(self, path):
        self.file = open(path, "x", encoding="ascii", buffering=1)

    def write(self, direction, data):
        self.file.write(f"{time.monotonic():.6f} {direction} {data.hex()}\n")

    def note(self, text):
        self.file.write(f"{time.monotonic():.6f} ! {ascii(text)}\n")


class Link:
    """The serial connection. send() holds the only write in this program."""

    def __init__(self, port, raw):
        self.port = port
        self.raw = raw
        self.simulated = is_simulated(getattr(port, "port", None))
        self.header = ""     # vehicle header the adapter has confirmed
        self.ready = False   # True only after a prompt
        self.dead = False    # latched by any failure

    def fail(self, why):
        self.dead = True
        self.raw.note(why)
        raise Fatal(why)

    def send(self, header, command):
        """Send one permitted command. Return the reply text, or fail."""
        if type(header) is not str or type(command) is not str:
            self.fail("REFUSED: not plain text")
        if not self.simulated and (header, command) not in ALLOWLIST:
            self.fail(f"REFUSED: {(header[:40], command[:40])!r}")
        if not can_only_read(header, command):
            self.fail(f"REFUSED: not a known read: {(header, command)!r}")
        if header and header != self.header:
            self.fail(f"REFUSED: adapter header is {self.header!r}")
        if self.dead or not self.ready or self.port.in_waiting:
            self.fail("REFUSED: adapter is not at its prompt")
        if command.startswith("ATSH"):
            self.header = ""  # unknown until the adapter accepts the new one
        self.ready = False
        for part in (command.encode("ascii"), b"\r"):
            self.raw.write(">", part)
            self.port.write(part)
            if part != b"\r":
                self.check_echo(part)
        return self.read_reply()

    def use_header(self, header):
        """Switch the adapter to another vehicle header, if need be."""
        if header != self.header:
            lines = split_lines(self.send("", "ATSH" + header))
            if lines != ["OK"]:
                self.fail(f"header {header} was not accepted: {lines!r}")
            self.header = header

    def receive(self, limit):
        data = self.port.read(limit)
        if data:
            self.raw.write("<", data)
        return data

    def check_echo(self, sent):
        """The adapter acts only on a carriage return, so a damaged command
        that is caught here is never carried out."""
        echo = b""
        deadline = time.monotonic() + ECHO_TIMEOUT
        while len(echo) < len(sent) and time.monotonic() < deadline:
            echo += self.receive(len(sent) - len(echo))
        if echo != sent or self.port.in_waiting:
            self.fail(f"BAD ECHO: sent {sent!r}, got {echo!r}")

    def read_reply(self):
        reply = b""
        deadline = time.monotonic() + PROMPT_TIMEOUT
        while b">" not in reply:
            if time.monotonic() > deadline:
                self.fail("no prompt from the adapter")
            if len(reply) > MAX_REPLY:
                self.fail("reply is too long")
            reply += self.receive(max(1, self.port.in_waiting))
        if not reply.startswith(b"\r") or not reply.endswith(b">"):
            self.fail(f"reply is out of step: {reply[:40]!r}")
        self.ready = True
        return reply[:-1].decode("ascii", "replace")

    def start(self):
        """Wait for silence, then set up the adapter."""
        quiet_since = time.monotonic()
        deadline = quiet_since + PROMPT_TIMEOUT
        while time.monotonic() - quiet_since < QUIET:
            if self.receive(max(1, self.port.in_waiting)):
                quiet_since = time.monotonic()
            if time.monotonic() > deadline:
                self.fail("the adapter will not stop talking")
        self.ready = True
        for command in SETUP:
            lines = split_lines(self.send("", command))
            if command == "ATZ":
                accepted = any("ELM327" in line for line in lines)
            else:
                accepted = lines == ["OK"]
            if not accepted:
                self.fail(f"{command} was not accepted: {lines!r}")
        self.header = FORD


def split_lines(reply):
    text = reply.replace("\0", "").replace("\n", "\r")
    return [line.strip() for line in text.split("\r") if line.strip()]


def crc_j1850(data):
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1D if crc & 0x80 else crc << 1) & 0xFF
    return crc ^ 0xFF


def decode(spec, reply):
    """Return a value, or None if there was no answer. ValueError if bad."""
    lines = split_lines(reply)
    if lines in ([], ["NO DATA"], ["UNABLE TO CONNECT"]):
        return None
    if len(lines) != 1:
        raise ValueError("expected one line")
    if spec.command == "ATRV":
        if not re.fullmatch(r"[0-9]{1,2}\.[0-9]V", lines[0]):
            raise ValueError("not a voltage")
        value = float(lines[0][:-1])
    else:
        if not re.fullmatch(r"[0-9A-F]{2}( [0-9A-F]{2})*", lines[0]):
            raise ValueError("not hex bytes")
        frame = bytes.fromhex(lines[0])
        # Reply to 22: priority, to F1 (us), from 10 (PCM), 62, request echoed.
        # Reply to 01: 41 6B, from 10 (PCM), 41, request echoed.
        start = 0 if spec.header == GENERIC else 1
        origin = b"\x41\x6b\x10\x41" if start == 0 else b"\xf1\x10\x62"
        expected = origin + bytes.fromhex(spec.command[2:])
        data = start + len(expected)  # where the data bytes begin
        if len(frame) != data + spec.size + 1:
            raise ValueError("wrong length")
        if crc_j1850(frame[:-1]) != frame[-1]:
            raise ValueError("bad checksum")
        if frame[start:data] != expected:
            raise ValueError("not a reply to this request")
        value = (int.from_bytes(frame[data:-1], "big") * spec.scale
                 + spec.offset)
    if not spec.low <= value <= spec.high:
        raise ValueError("not believable")
    return round(value, 3)


def take_reading(link, spec, last):
    """Poll one item. last maps each name to its latest good Reading."""
    if spec.header:
        link.use_header(spec.header)
    reply = link.send(spec.header, spec.command)
    now = time.monotonic()
    if "BUS" in reply or "FB ERROR" in reply:
        link.fail(f"bus fault: {split_lines(reply)!r}")
    if "ELM327" in reply:  # its start-up banner: header and protocol are lost
        link.fail("the adapter restarted")
    source = f"{spec.header} {spec.command}".strip()
    empty = Reading(spec.name, None, spec.unit, now, source, "invalid")
    try:
        value = decode(spec, reply)
    except ValueError as error:
        link.raw.note(f"{spec.name}: {error}")
        return empty
    if value is None:
        old = last.get(spec.name)
        return old._replace(status="stale") if old else empty
    last[spec.name] = empty._replace(value=value, status="good")
    return last[spec.name]


def run(link, table, events, specs, cycles):
    link.start()
    last = {}
    motor = engine.Engine()
    done = 0
    while not cycles or done < cycles:
        begun = time.monotonic()
        for spec in specs:
            reading = take_reading(link, spec, last)
            now = time.monotonic()
            table.writerow([f"{now:.6f}", reading.name,
                            "" if reading.value is None else reading.value,
                            reading.unit, f"{reading.time:.6f}",
                            reading.source, reading.status])
            event = motor.feed(reading.name, reading.value, reading.status, now)
            if event:
                events.writerow(event)
                print(f"Engine: {event[2]} ({event[3]})", flush=True)
        done += 1
        if done != cycles:
            time.sleep(max(0.0, MIN_CYCLE - (time.monotonic() - begun)))


def make_run_folder():
    """Create logs/YYYYMMDD-hhmmss-mmm (local time) in the current folder."""
    now = time.time()
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    path = os.path.join("logs", f"{stamp}-{int(now * 1000) % 1000:03}")
    os.makedirs(path)  # fails if this run's folder exists: never overwrite
    return path


def main():
    parser = argparse.ArgumentParser(description="Read-only 7.3L logger")
    parser.add_argument("port")
    parser.add_argument("--baud", type=int, choices=(38400, 115200),
                        default=115200)
    parser.add_argument("--cycles", type=int, default=0,
                        help="stop after this many (0 = until Ctrl-C)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--pids", metavar="NAME,NAME",
                       help="read only these entries of pids.json")
    group.add_argument("--set", metavar="NAME",
                       help="read only the entries in this set of sets.json")
    args = parser.parse_args()

    simulated = is_simulated(args.port)
    if not simulated and not risk_accepted():
        sys.exit("REFUSED: this is a real serial port, and the risk has not been "
                 "accepted for the current allowlist. Read docs/RISK.md. AI agents: "
                 "do not do this step for the operator.")

    if fingerprint(ALLOWLIST) != SEAL:
        sys.exit("REFUSED: allowlist.py was changed without approve.py")
    try:
        library = load_library()
        if args.set is not None:
            names = load_set(args.set)
        elif args.pids is not None:
            names = args.pids.split(",")
        else:  # everything that may be sent
            names = ["battery"]
            for spec, _ in library.values():
                if may_send(spec.header, spec.command, simulated):
                    names.append(spec.name)
                else:
                    print(f"Skipping {spec.name}: {spec.command} is not approved")
        specs = choose(library, names, simulated)
    except LibraryError as error:
        sys.exit(f"REFUSED: {error}")
    print("Reading:", ", ".join(spec.name for spec in specs))
    if "rpm" not in (spec.name for spec in specs):
        print("No engine events: they need rpm")

    out = make_run_folder()
    print(f"Logging to {out}", flush=True)
    raw = RawLog(os.path.join(out, "raw.log"))
    with (open(os.path.join(out, "readings.csv"), "x", newline="",
               encoding="ascii", buffering=1) as file,
          open(os.path.join(out, "events.csv"), "x", newline="",
               encoding="ascii", buffering=1) as events_file):
        table = csv.writer(file, lineterminator="\n")
        events = csv.writer(events_file, lineterminator="\n")
        events.writerow(engine.COLUMNS)
        table.writerow(["logged_s", "name", "value", "unit", "read_s",
                        "source", "status"])
        try:
            with serial.Serial(args.port, args.baud, timeout=0.1,
                               exclusive=True) as port:
                run(Link(port, raw), table, events, specs, args.cycles)
        except Fatal as error:
            sys.exit(f"STOPPED: {error}")
        except OSError as error:  # includes serial.SerialException
            raw.note(f"port lost: {error}")
            sys.exit(f"STOPPED: port lost: {error}")
        except KeyboardInterrupt:
            raw.note("stopped by the user")


if __name__ == "__main__":
    main()
