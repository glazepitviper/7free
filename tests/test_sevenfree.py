# SPDX-License-Identifier: GPL-3.0-only
"""Run from the repo root:  python -m unittest discover -s tests -v

SEVENFREE can name the logger in another copy of the program. The sabotage tests use that.
"""
import csv
import json
import os
import pty
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fake_adapter import (SYNTHETIC, AnsweringAdapter, FakeAdapter, answer_for, crc, exchange,
                          frame, load, synthetic)

HERE = Path(__file__).resolve().parent
LOGGER = Path(os.environ.get("SEVENFREE", HERE.parent / "sevenfree.py"))
sys.path.insert(0, str(LOGGER.parent))
import approve  # noqa: E402
import bench_latency  # noqa: E402
import engine  # noqa: E402
import sevenfree as sf  # noqa: E402

PROGRAM = ("sevenfree.py", "allowlist.py", "approve.py", "pids.json",
           "sets.json", "engine.py", "check_log.py",
           "bench_latency.py")
EXPECTED = sf.ALLOWLIST
# Written out by hand, on purpose: these never change when a PID is approved.
ADAPTER = {"ATZ", "ATM0", "ATTP1", "ATH1", "ATSHC410F1", "ATRV"}
GENERIC = {("616AF1", "010C"), ("616AF1", "010D"), ("616AF1", "010F"),
           ("616AF1", "0111")}
HARMFUL = ("", "\r", " ", "04", "14", "1434", "11B3", "11", "10", "2701",
           "2F1434", "301434", "3181", "3281", "34", "36", "3B1434", "0902",
           "03", "0100", "0101", "010C", "010D", "010C1", "010C0D", "0C",
           "010c", "0105", "010E", "0110", "0112", "01110", "0904", "2211B", "2211B30", "2211b3", " 2211B3", "2211B3 ",
           "2211B3\r", "2211B3\n", "2211B3\r04", "22 11 B3", "\uff12211B3",
           "ATSP1", "ATSP0", "ATPP00SV00", "ATMA", "ATSD00", "atz")
COMMANDS = {command for _, command in EXPECTED} | {"ATSH616AF1"} | {
    spec.command for spec, _ in sf.load_library().values()}
# Names that cannot exist: a sabotaged copy must never find a real adapter here.
ABSENT_PORTS = ("/dev/ttyUSB999", "/dev/ttyACM999", "/dev/ttyS999",
                "/dev/pts/../ttyUSB999", "COM999", "socket://127.0.0.1:1")
REAL_PORTS = ("/dev/ttyUSB0", "/dev/pts/../ttyUSB0", "COM3", "", None)


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.out = self.dir / "out"  # the logger is started in here

    def start_fake(self, events):
        fake = FakeAdapter(events)
        self.addCleanup(fake.stop)
        fake.start()
        return fake

    def command(self, port, cycles):
        self.out.mkdir(exist_ok=True)
        return [sys.executable, str(LOGGER), port, "--cycles", str(cycles)]

    def logged(self, name):
        """Path of a log file from the only run started in self.out."""
        [path] = self.out.glob(f"logs/*/{name}")
        return path

    def log(self, events, cycles=1, prefix=()):
        fake = self.start_fake(events)
        done = subprocess.run([*prefix, *self.command(fake.path, cycles)],
                              cwd=self.out, capture_output=True, text=True,
                              timeout=60)
        fake.stop()
        return fake, done

    def rows(self):
        with open(self.logged("readings.csv"), newline="") as file:
            return list(csv.DictReader(file))

    def raw_sent(self):
        return b"".join(data for _, way, data in load(self.logged("raw.log"))
                        if way == ">")

    def assert_only_allowed(self, sent):
        """Every byte sent is a whole allowed command plus a return."""
        self.assertTrue(sent.endswith(b"\r"))
        for command in sent[:-1].split(b"\r"):
            self.assertIn(command.decode("ascii"), COMMANDS)


class MemoryPort:
    """A port in memory that echoes, answers OK, and records writes."""

    answer = b"\rOK\r\r>"

    def __init__(self, name):
        self.port = name
        self.written = b""
        self.waiting = b""

    @property
    def in_waiting(self):
        return len(self.waiting)

    def write(self, data):
        self.written += data
        self.waiting += self.answer if data == b"\r" else data

    def read(self, size):
        data, self.waiting = self.waiting[:size], self.waiting[size:]
        return data


class SendGuard(Case):
    def link(self, name="/dev/ttyUSB0"):
        """By default a link to a real port, which is the stricter case."""
        path = self.dir / f"raw{random.random()}"
        raw = sf.RawLog(path)
        self.addCleanup(raw.file.close)
        link = sf.Link(MemoryPort(name), raw)
        link.ready = True
        link.header = "C410F1"
        return link

    def assert_refused(self, header, command):
        link = self.link()
        with self.assertRaises(sf.Fatal, msg=repr((header, command))):
            link.send(header, command)
        self.assertEqual(link.port.written, b"", repr((header, command)))
        self.assertTrue(link.dead)
        link.raw.file.close()  # thousands of tries: do not run out of files

    def allow_only_the_list(self):
        """Switch off the fixed rule, so that the allowlist is tested alone."""
        patch = mock.patch.object(sf, "can_only_read", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)

    def test_allowlist_is_sealed_and_only_reads(self):
        self.assertIs(type(sf.ALLOWLIST), frozenset)
        self.assertEqual(sf.fingerprint(sf.ALLOWLIST), sf.SEAL)
        self.assertEqual({c for h, c in sf.ALLOWLIST if h == ""},
                         ADAPTER)
        for header, command in sf.ALLOWLIST:
            if header and (header, command) not in GENERIC:
                self.assertEqual(header, "C410F1")
                self.assertRegex(command, r"\A22[0-9A-F]{4}\Z")

    def test_a_real_port_gets_only_the_approved_list(self):
        """Whether or not the risk was accepted: send() does not look at that."""
        gear = ("C410F1", "2211B3")
        for name in REAL_PORTS:
            for header, command in (("C410F1", "220001"), ("616AF1", "010C"),
                                    ("", "ATSH616AF1")):
                link = self.link(name)
                link.header = header
                with self.assertRaisesRegex(sf.Fatal, "REFUSED"):
                    link.send(header, command)
                self.assertEqual(link.port.written, b"", name)
                self.assertFalse(sf.may_send(header, command, link.simulated))
            with mock.patch.object(sf, "ALLOWLIST", sf.ALLOWLIST - {gear}):
                with self.assertRaisesRegex(sf.Fatal, "REFUSED"):
                    self.link(name).send(*gear)
            link = self.link(name)
            link.send(*gear)
            self.assertEqual(link.port.written, b"2211B3\r")

    def test_simulation_needs_no_approval_but_still_only_reads(self):
        for header, command in (("C410F1", "220001"), ("616AF1", "010C"),
                                ("", "ATSH616AF1")):
            link = self.link("/dev/pts/0")
            link.header = header
            link.send(header, command)
            self.assertEqual(link.port.written, command.encode() + b"\r")
            self.assertTrue(sf.may_send(header, command, True))
        for command in HARMFUL:
            for header in ("", "C410F1", "616AF1"):
                if (header, command) in GENERIC:
                    continue
                self.assertFalse(sf.may_send(header, command, True))
                link = self.link("/dev/pts/0")
                link.header = header
                with self.assertRaises(sf.Fatal, msg=repr(command)):
                    link.send(header, command)
                self.assertEqual(link.port.written, b"")
                link.raw.file.close()

    def test_fixed_rule_holds_even_if_the_list_is_bad(self):
        pairs = {(h, c) for c in HARMFUL for h in ("", "C410F1", "616AF1")}
        pairs |= {("616AF1", "2211B3"), ("", "2211B3"), ("C410F1", "ATZ"),
                  ("", "ATSH6C10F1"), ("", "ATSH")}
        pairs -= GENERIC
        with mock.patch.object(sf, "ALLOWLIST", frozenset(pairs)):
            for header, command in pairs:
                link = self.link()
                link.header = header  # so that no later check can refuse it
                with self.assertRaisesRegex(sf.Fatal, "not a known read"):
                    link.send(header, command)
                self.assertEqual(link.port.written, b"")
                link.raw.file.close()

    def test_every_allowed_pair_is_sent_exactly(self):
        for header, command in EXPECTED:
            link = self.link()
            link.header = header or "C410F1"
            link.send(header, command)
            self.assertEqual(link.port.written, command.encode() + b"\r")

    def test_harmful_and_near_miss_commands_are_refused(self):
        self.allow_only_the_list()
        for command in HARMFUL:
            for header in ("", "C410F1"):
                self.assert_refused(header, command)

    def test_right_command_with_wrong_header_is_refused(self):
        self.allow_only_the_list()
        for header, command in EXPECTED:
            for other in ("", "C410F1", "616AF1", "c410f1", "C410F1 "):
                if (other, command) not in EXPECTED:
                    self.assert_refused(other, command)

    def test_header_must_be_confirmed_by_the_adapter(self):
        link = self.link()
        link.header = ""
        with self.assertRaises(sf.Fatal):
            link.send("C410F1", "2211B3")
        self.assertEqual(link.port.written, b"")

    def test_header_is_unknown_until_a_switch_is_accepted(self):
        link = self.link("/dev/pts/0")
        link.use_header("C410F1")  # already set: nothing to send
        self.assertEqual(link.port.written, b"")
        link.use_header("616AF1")
        self.assertEqual(link.port.written, b"ATSH616AF1\r")
        link.send("616AF1", "010C")
        for answer in (b"\r?\r\r>", b"\rOK\rOK\r\r>", b"\r\r>"):
            link = self.link("/dev/pts/0")
            link.port.answer = answer
            with self.assertRaisesRegex(sf.Fatal, "was not accepted"):
                link.use_header("616AF1")
            self.assertEqual(link.header, "")
        link = self.link("/dev/pts/0")
        link.send("", "ATSH616AF1")  # sent without use_header()
        with self.assertRaises(sf.Fatal):
            link.send("C410F1", "2211B3")
        self.assertEqual(link.port.written, b"ATSH616AF1\r")

    def test_nothing_is_sent_without_a_prompt(self):
        link = self.link()
        link.ready = False
        with self.assertRaises(sf.Fatal):
            link.send("", "ATRV")
        self.assertEqual(link.port.written, b"")

    def test_nothing_is_sent_while_input_is_unread(self):
        link = self.link()
        link.port.waiting = b"?"
        with self.assertRaises(sf.Fatal):
            link.send("", "ATRV")
        self.assertEqual(link.port.written, b"")

    def test_nothing_is_sent_after_an_unfinished_command(self):
        """The adapter is busy until its next prompt, however send() ended."""
        link = self.link()
        with mock.patch.object(link.port, "write", side_effect=OSError):
            with self.assertRaises(OSError):
                link.send("", "ATRV")
        with self.assertRaises(sf.Fatal):
            link.send("", "ATRV")
        self.assertEqual(link.port.written, b"")

    def test_reply_must_end_at_the_prompt(self):
        link = self.link()
        link.port.answer = b"\rOK\r\r>?"
        with self.assertRaisesRegex(sf.Fatal, "out of step"):
            link.send("", "ATRV")

    def test_endless_reply_is_cut_off(self):
        link = self.link()
        link.port.answer = b"\r" + b"A" * (sf.MAX_REPLY + 1)
        with self.assertRaisesRegex(sf.Fatal, "too long"):
            link.send("", "ATRV")

    def test_nothing_is_sent_after_a_failure(self):
        link = self.link()
        with self.assertRaises(sf.Fatal):
            link.send("C410F1", "04")
        with self.assertRaises(sf.Fatal):
            link.send("", "ATRV")
        self.assertEqual(link.port.written, b"")

    def test_disguised_text_is_refused(self):
        class Liar(str):
            def __hash__(self):
                return hash("ATRV")

            def __eq__(self, other):
                return True

            def encode(self, *_):
                return b"04"
        self.assert_refused("", Liar("ATRV"))
        for odd in (None, 0, b"ATRV", ["ATRV"], ("ATRV",), {}, 1.5):
            self.assert_refused("", odd)
            self.assert_refused(odd, "ATRV")

    def test_random_input(self):
        self.allow_only_the_list()
        seed = random.randrange(2**32)
        rng = random.Random(seed)
        pairs = sorted(EXPECTED)
        for _ in range(20000):
            header, command = rng.choice(pairs)
            if rng.random() < 0.5:  # damage a real command
                letters = list(command)
                for _ in range(rng.randint(1, 3)):
                    at = rng.randrange(len(letters) + 1)
                    new = rng.choice(["", chr(rng.randrange(256)),
                                      rng.choice("0123456789ABCDEF")])
                    letters[at:at + rng.randint(0, 1)] = new
                command = "".join(letters)
            else:
                command = "".join(chr(rng.randrange(0x250))
                                  for _ in range(rng.randrange(12)))
            if (header, command) not in EXPECTED:
                with self.subTest(seed=seed):
                    self.assert_refused(header, command)


class Decoding(Case):
    def spec(self, name):
        return ({"battery": sf.BATTERY}.get(name)
                or sf.load_library()[name][0])

    def test_checksum_against_published_examples(self):
        # "123456789" -> 4B is the catalogue check value for CRC-8/SAE-J1850.
        for function in (sf.crc_j1850, crc):
            self.assertEqual(function(b"123456789"), 0x4B)

    def test_values_worked_out_by_hand(self):
        want = {"battery": 12.6, "gear": 4, "slip": 5, "trans_temp": 180,
                "oil_temp": 90, "icp": 499.89, "ipr": 10.156, "map": 14.718,
                "baro": 14.718, "ebp": 14.79, "rpm": 1900, "speed": 80,
                "tcc_command": 100, "pedal": 50.196, "iat": 50,
                "pulse_width": 2, "mass_fuel": 20, "volume_fuel": 25,
                "manifold_temp": 86, "pcm_voltage": 14, "coolant_raw": 126,
                "pedal_volts_raw": 291, "trans_temp_sensor": 153.998,
                "iat_sensor": 90.448, "fuel_level": 50.196,
                "output_speed": 2000, "line_pressure": 20, "pedal_ford": 50.196}
        self.assertEqual(set(want), {"battery", *sf.load_library()})
        for name in want:
            spec = self.spec(name)
            reply = f"\r{answer_for(spec.command)}\r\r"
            self.assertAlmostEqual(sf.decode(spec, reply), want[spec.name], 2)

    def test_a_full_scale_percentage_is_believed(self):
        """A floored pedal is 255: rounding must not push it past 100."""
        for name, (spec, _) in sf.load_library().items():
            if spec.unit == "%" and spec.size == 1:
                with self.subTest(name):
                    reply = frame(spec.command, "FF")
                    self.assertAlmostEqual(sf.decode(spec, reply),
                                           255 * spec.scale, 2)

    def test_a_captured_rpm_reply(self):
        """Posted on a Ford Explorer forum, and its checksum is right:
        explorerforum.com/forums/threads/183165"""
        self.assertEqual(
            sf.decode(self.spec("rpm"), "\r41 6B 10 41 0C 00 00 DC\r\r"), 0)

    def test_bad_generic_replies_are_never_values(self):
        for reply in (frame("010C", "1DB0", "486B10"),
                      frame("010C", "1DB0", "416B18"),
                      frame("010C", "1DB0", "C4F110"), frame("010D", "50"),
                      frame("010C", "1D"), frame("010C", "1DB000"),
                      frame("010C", "FFFF"), frame("221DB0", "1DB0")):
            with self.assertRaises(ValueError, msg=reply):
                sf.decode(self.spec("rpm"), reply)

    def test_bad_replies_are_never_values(self):
        gear = self.spec("gear")
        good = frame("2211B3", "08")
        bad = [good[:-2] + "00", good[:-3], good + " 00", good.lower(),
               frame("2211B8", "08"), frame("2211B3", "0800"),
               frame("2211B3", "FF"), frame("2211B3", "08", "C4F128"),
               frame("2211B3", "08", "C41010"), good + "\r" + good, "?",
               "STOPPED", "7F 22 11", good + " <DATA ERROR", "\ufffd\x01"]
        for reply in bad:
            with self.assertRaises(ValueError, msg=reply):
                sf.decode(gear, reply)

    def test_every_single_bit_error_is_caught(self):
        good = bytes.fromhex(frame("2211B8", "0014"))
        for bit in range(len(good) * 8):
            flipped = bytearray(good)
            flipped[bit // 8] ^= 1 << bit % 8
            with self.assertRaises(ValueError):
                sf.decode(self.spec("slip"), flipped.hex(" ").upper())

    def test_hand_checked_file(self):
        """The owner's file. Columns: name,data_hex,value"""
        path = HERE / "hand_checked.csv"
        if not path.exists():
            self.skipTest("tests/hand_checked.csv is the owner's to write")
        with open(path, newline="") as file:
            for row in csv.DictReader(file):
                spec = self.spec(row["name"])
                value = sf.decode(spec, frame(spec.command, row["data_hex"]))
                self.assertAlmostEqual(value, float(row["value"]), 2, str(row))


class Latency(Case):
    def bench(self, port):
        self.out.mkdir(exist_ok=True)
        return subprocess.run(
            [sys.executable, str(LOGGER.parent / "bench_latency.py"), port],
            cwd=self.out, capture_output=True, text=True, timeout=30)

    def test_it_sends_only_adapter_commands(self):
        fake = AnsweringAdapter()
        self.addCleanup(fake.stop)
        fake.start()
        done = self.bench(fake.path)
        fake.stop()
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(self.raw_sent(), fake.received)
        sent = fake.received.decode("ascii").split("\r")[:-1]
        self.assertEqual(sent[:5], list(sf.SETUP))
        self.assertEqual(set(sent[5:]), {"ATRV"})
        self.assertGreaterEqual(len(sent), 5 + bench_latency.ROUNDS)
        self.assertIn("as found", done.stdout)

    @unittest.skipIf((LOGGER.parent / "ACCEPT_RISK.txt").exists(),
                     "this copy has accepted the risk")
    def test_real_ports_need_acceptance(self):
        for port in ABSENT_PORTS:
            self.assertIn("REFUSED", self.bench(port).stderr)
        self.assertFalse((self.out / "logs").exists())

    def test_apple_driver_is_given_milliseconds(self):
        port = mock.Mock()
        with (mock.patch.object(bench_latency.sys, "platform", "darwin"),
              mock.patch.object(bench_latency.fcntl, "ioctl") as ioctl):
            self.assertIsNone(bench_latency.set_latency(port, 1))
            self.assertEqual(ioctl.call_args.args[1], 0x80085400)
            self.assertEqual(ioctl.call_args.args[2], (1).to_bytes(8, sys.byteorder))
            ioctl.side_effect = OSError("no")
            self.assertEqual(bench_latency.set_latency(port, 1), "no")


class Library(Case):
    def load(self, text):
        path = self.dir / "pids.json"
        path.write_text(text)
        return sf.load_library(path)

    def test_bad_libraries_are_refused(self):
        good = json.loads((LOGGER.parent / "pids.json").read_text())["gear"]
        self.assertIn("gear", self.load(json.dumps({"gear": good})))
        for change in ({"request": "2211b3"}, {"request": "2211B"},
                       {"request": ""}, {"request": 2211}, {"request": None},
                       {"bytes": 0}, {"bytes": 5}, {"bytes": True},
                       {"bytes": "1"}, {"scale": "n / 2"}, {"scale": 0},
                       {"scale": True}, {"scale": float("nan")},
                       {"offset": float("inf")}, {"low": 10}, {"low": None},
                       {"unit": "\u00b0F"}, {"unit": "F\n"}, {"unit": 1}):
            with self.subTest(change), self.assertRaises(sf.LibraryError):
                self.load(json.dumps({"gear": {**good, **change}}))
        one = json.dumps(good)
        for text in ("", "[]", "{", '{"gear": 1}', '{"gear": {}}',
                     f'{{"Gear": {one}}}', f'{{"battery": {one}}}',
                     f'{{"gear": {one}, "gear": {one}}}',
                     f'{{"gear": {one}, "also": {one}}}'):
            with self.subTest(text[:30]), self.assertRaises(sf.LibraryError):
                self.load(text)


class CheckingLogs(Case):
    def check(self, *paths):
        return subprocess.run(
            [sys.executable, str(LOGGER.parent / "check_log.py"), *map(str, paths)],
            capture_output=True, text=True, timeout=20)

    def test_counts_and_values_from_a_run(self):
        self.log(synthetic(3, {
            (1, "2211B3"): exchange("2211B3", "NO DATA"),
            (1, "221446"): exchange("221446", frame("221446", "036D")[:-2] + "00"),
        }), 3)
        raw = self.logged("raw.log")
        with open(raw, "a", encoding="ascii") as file:  # stopped in mid-request
            file.write(f"9999999.0 > {b'2211B8'.hex()}\n")
        done = self.check(raw)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        rows = {line.split()[0]: line.split() for line in done.stdout.splitlines()
                if line.strip()}
        # asked, good, silent, bad, cut, min, median, max
        self.assertEqual(rows["gear"][1:9],
                         ["3", "2", "1", "0", "0", "4.00", "4.00", "4.00"])
        self.assertEqual(rows["icp"][1:6], ["3", "2", "0", "1", "0"])
        self.assertEqual(rows["slip"][1:6], ["4", "3", "0", "0", "1"])
        self.assertEqual(rows["exhaust_gauge"][3:6], ["0.07", "0.07", "0.07"])
        self.assertIn("icp: first bad reply: bad checksum", done.stdout)
        self.assertEqual(set(rows) >= {"battery", *sf.load_library()}, True)

    def test_unreadable_logs_are_reported(self):
        bad = self.dir / "raw.log"
        for text in ("nonsense\n", "1.0 > zz\n"):
            bad.write_text(text)
            done = self.check(bad)
            self.assertIn("Cannot read that", done.stderr)
        self.assertIn("Cannot read that", self.check(self.dir / "none").stderr)

    def test_scores_in_the_library_are_real_levels(self):
        for name, (_, entry) in sf.load_library().items():
            with self.subTest(name):
                self.assertIn(entry["stability"], ("S0", "S1", "S2", "S3", "X"))
                self.assertIn(entry["accuracy"], ("-", "A0", "A1", "A2", "A3"))


class Choosing(Case):
    """--pids and --set, against an adapter that answers anything."""

    def choose(self, *args):
        self.fake = AnsweringAdapter()
        self.addCleanup(self.fake.stop)
        self.fake.start()
        self.out.mkdir()
        done = subprocess.run([*self.command(self.fake.path, 1), *args],
                              cwd=self.out, capture_output=True, text=True,
                              timeout=30)
        self.fake.stop()
        return done

    def assert_reads(self, names, *args):
        done = self.choose(*args)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        rows = self.rows()
        self.assertEqual([row["name"] for row in rows], names)
        self.assertEqual({row["status"] for row in rows}, {"good"})
        polled = self.fake.received.decode().split("\r")[5:-1]
        self.assertEqual(polled, [row["source"].split()[-1] for row in rows])

    def test_only_the_chosen_pids_are_sent(self):
        self.assert_reads(["battery", "slip", "gear"], "--pids", "slip,gear")

    def test_battery_alone_sends_nothing_to_the_truck(self):
        self.assert_reads(["battery"], "--pids", "battery")
        self.assertNotIn(b"\r22", self.fake.received)

    def test_a_named_set(self):
        self.assert_reads(["battery", "oil_temp", "icp", "ipr"],
                          "--set", "injection")

    def test_every_set_can_be_used(self):
        library = sf.load_library()
        for name in sf.read_json(sf.SETS):
            with self.subTest(name):
                sf.choose(library, sf.load_set(name), True)

    def test_header_is_switched_only_when_needed(self):
        done = self.choose("--pids", "rpm,speed,gear")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual([row["value"] for row in self.rows()[1:]],
                         ["1900.0", "80", "4.0"])
        self.assertEqual(self.fake.received.decode().split("\r")[5:-1],
                         ["ATRV", "ATSH616AF1", "010C", "010D", "ATSHC410F1",
                          "2211B3"])

    def test_bad_choices_send_nothing(self):
        for number, args in enumerate((
                ["--pids", "nothing"], ["--pids", ""], ["--pids", "gear,"],
                ["--pids", "gear,gear"], ["--pids", "2211B3"],
                ["--pids", "gear, slip"], ["--set", "nothing"], ["--set", ""],
                ["--pids", "gear", "--set", "towing"])):
            with self.subTest(args):
                self.out = self.dir / f"bad{number}"
                done = self.choose(*args)
                self.assertNotEqual(done.returncode, 0)
                self.assertNotIn("Traceback", done.stderr)
                self.assertEqual(self.fake.received, b"")
                self.assertFalse((self.out / "logs").exists())

    def test_unapproved_pid_cannot_be_chosen(self):
        library = sf.load_library()
        spec, entry = library["gear"]
        library["extra"] = spec._replace(name="extra", command="220001"), entry
        with self.assertRaisesRegex(sf.LibraryError, "not approved"):
            sf.choose(library, ["gear", "extra"], False)
        self.assertEqual(
            len(sf.choose(library, ["gear", "extra"], True)), 3)
        library["extra"] = spec._replace(name="extra", command="04"), entry
        with self.assertRaisesRegex(sf.LibraryError, "not approved"):
            sf.choose(library, ["gear", "extra"], True)

    def test_bad_set_files_are_refused(self):
        path = self.dir / "sets.json"
        for text in ("", "[]", "1", '{"a": "gear"}', '{"a": [1]}',
                     '{"a": null}', '{"a": ["gear"], "a": ["slip"]}'):
            path.write_text(text)
            with self.subTest(text), self.assertRaises(sf.LibraryError):
                sf.load_set("a", path)


class EngineStates(Case):
    """Invented engine speeds, one per second. None is a missing reply."""

    def events(self, *speeds):
        motor, found = engine.Engine(), []
        for now, rpm in enumerate(speeds):
            status = "stale" if rpm is None else "good"
            # A stale reading repeats the last good value. It must not count.
            row = motor.feed("rpm", 700 if rpm is None else rpm, status, now)
            if row:
                found.append((row[2], round(float(row[1]))))  # event, since
        return found

    def test_normal_start_and_stop(self):
        self.assertEqual(
            self.events(0, 0, 0, 0, 150, 200, 650, 700, 700, 700, 0, 0, 0),
            [("seen", 0), ("cranking", 4), ("started", 6), ("stopped", 10)])

    def test_start_too_quick_to_see_cranking(self):
        self.assertEqual(self.events(0, 0, 0, 650, 650, 650),
                         [("seen", 0), ("started", 3)])

    def test_crank_without_a_start(self):
        self.assertEqual(self.events(0, 0, 0, 150, 150, 0, 0, 0),
                         [("seen", 0), ("cranking", 3), ("no_start", 5)])

    def test_slowing_down_is_not_cranking(self):
        self.assertEqual(
            self.events(650, 650, 650, 390, 200, 90, 0, 0, 0),
            [("seen", 0), ("stopped", 6)])

    def test_one_or_two_odd_readings_change_nothing(self):
        for odd in (0, None, 100):
            with self.subTest(odd):
                self.assertEqual(
                    self.events(650, 650, 650, odd, odd, 650, odd, odd, 650),
                    [("seen", 0)])

    def test_silence_is_never_called_a_stop(self):
        self.assertEqual(self.events(650, 650, 650, None, None, None, None),
                         [("seen", 0), ("no_reply", 3)])

    def test_what_happened_during_silence(self):
        gap = [None] * 3
        for before, after, event in ((0, 650, "started"), (650, 0, "stopped"),
                                     (650, 650, "seen"), (0, 0, "seen")):
            with self.subTest(before=before, after=after):
                self.assertEqual(
                    self.events(*[before] * 3, *gap, *[after] * 3),
                    [("seen", 0), ("no_reply", 3), (event, 6)])

    def test_slow_turning_with_nothing_before_it_is_not_guessed(self):
        self.assertEqual(self.events(150, 150, 150, 150), [])
        self.assertEqual(self.events(150, 650, 650, 650), [("seen", 1)])

    def test_edge_of_running(self):
        self.assertEqual(self.events(0, 0, 0, 399.75)[-1], ("cranking", 3))
        self.assertEqual(self.events(0, 0, 0, 400, 400, 400)[-1],
                         ("started", 3))

    def test_whole_program_and_the_same_from_its_csv(self):
        speeds = ("0000",) * 3 + ("02D0",) + ("0A28",) * 3 + ("0000",) * 3
        changes = {(cycle, "010C"): exchange("010C", frame("010C", raw))
                   for cycle, raw in enumerate(speeds)}
        _, done = self.log(synthetic(10, changes), 10)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        text = self.logged("events.csv").read_text()
        rows = list(csv.DictReader(text.splitlines()))
        self.assertEqual([row["event"] for row in rows],
                         ["seen", "cranking", "started", "stopped"])
        self.assertEqual({row["battery"] for row in rows}, {"12.6"})
        self.assertIn("Engine: started (running)", done.stdout)
        again = subprocess.run(
            [sys.executable, str(LOGGER.parent / "engine.py"),
             str(self.logged("readings.csv"))],
            capture_output=True, text=True, timeout=20)
        self.assertEqual((again.stdout, again.stderr), (text, ""))

    def test_without_rpm_it_says_so(self):
        fake = AnsweringAdapter()
        self.addCleanup(fake.stop)
        fake.start()
        done = subprocess.run([*self.command(fake.path, 1), "--pids", "gear"],
                              cwd=self.out, capture_output=True, text=True,
                              timeout=30)
        self.assertIn("No engine events", done.stdout)
        self.assertEqual(self.logged("events.csv").read_text().count("\n"), 1)


class Approving(Case):
    """approve.py and the seal, on a copy of the program."""

    def setUp(self):
        super().setUp()
        self.copy = self.dir / "copy"
        self.copy.mkdir()
        for name in PROGRAM:
            shutil.copy(LOGGER.parent / name, self.copy)
        self.library = json.loads((self.copy / "pids.json").read_text())
        self.before = (self.copy / "allowlist.py").read_text()

    def add(self, name, request):
        self.library[name] = {**self.library["gear"], "request": request}
        (self.copy / "pids.json").write_text(json.dumps(self.library))

    def approve(self, *args, typed=None):
        """Run approve.py at a terminal, or with the right answer piped in."""
        command = [sys.executable, str(self.copy / "approve.py"), *args]
        master, slave = pty.openpty()
        try:
            if typed is None:
                source = {"input": "220001\n"}
            else:
                os.write(master, typed.encode() + b"\n")
                source = {"stdin": slave}
            return subprocess.run(command, **source, capture_output=True,
                                  text=True, timeout=20)
        finally:
            os.close(slave)
            os.close(master)

    def session(self, events):
        fake = self.start_fake(events)
        self.out.mkdir(exist_ok=True)
        done = subprocess.run(
            [sys.executable, str(self.copy / "sevenfree.py"), fake.path,
             "--cycles", "1"],
            cwd=self.out, capture_output=True, text=True, timeout=60)
        fake.stop()
        return fake, done

    def assert_unchanged(self):
        self.assertEqual((self.copy / "allowlist.py").read_text(), self.before)

    def test_approve_then_log_then_revoke(self):
        self.add("extra", "220001")
        done = self.approve("extra", typed="220001")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("REAL TRUCK", done.stdout)
        self.assertIn('("C410F1", "220001")',
                      (self.copy / "allowlist.py").read_text())
        fake, done = self.session(
            synthetic() + exchange("220001", frame("220001", "08")))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(b"220001\r", fake.received)
        self.assertEqual(self.rows()[-1]["value"], "4.0")

        self.assertEqual(self.approve("--revoke", "220001").returncode, 0)
        self.assert_unchanged()

    def test_generic_header_goes_with_its_last_request(self):
        for name, request in (("rpm", "010C"), ("speed", "010D")):
            done = self.approve(name, typed=request)
            self.assertIn("ATSH616AF1", done.stdout)
        for request in ("010C", "010D"):
            self.assertIn('("", "ATSH616AF1")',
                          (self.copy / "allowlist.py").read_text())
            self.assertEqual(self.approve("--revoke", request).returncode, 0)
        self.assert_unchanged()

    def test_harmful_requests_can_never_be_approved(self):
        for request, words in (("04", "CLEARS STORED CODES"),
                               ("1434", "CLEARS STORED CODES"),
                               ("11B3", "RESETS"), ("3B1434", "WRITES"),
                               ("0902", "not a read"), ("0101", "NEVER"),
                               ("2211B300", "NEVER")):
            with self.subTest(request):
                self.add("extra", request)
                done = self.approve("extra", typed=request)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(words, done.stderr)
                self.assert_unchanged()

    def test_approval_needs_a_person_and_the_exact_request(self):
        self.add("extra", "220001")
        for args, typed in ((["extra"], None), (["extra"], "y"),
                            (["extra"], ""), (["extra"], "220002"),
                            (["nothing"], "220001"),
                            (["--revoke", "ATZ"], None),
                            (["--revoke", "220001"], None)):
            with self.subTest(args=args, typed=typed):
                self.assertNotEqual(self.approve(*args, typed=typed).returncode,
                                    0)
                self.assert_unchanged()

    def test_hand_edited_allowlist_stops_everything(self):
        text = self.before.replace('"2211B3"', '"2211B4"')
        self.assertNotEqual(text, self.before)
        (self.copy / "allowlist.py").write_text(text)
        fake, done = self.session(synthetic())
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("REFUSED", done.stderr)
        self.assertEqual(fake.received, b"")
        self.assertIn("REFUSED", self.approve("gear", typed="2211B3").stderr)

    def test_harmful_library_request_is_not_sent(self):
        self.add("gear", "1434")
        events = synthetic(1, {(0, "2211B3"): []})
        fake, done = self.session(events)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Skipping gear", done.stdout)
        self.assertNotIn(b"\r1434", fake.received)
        self.assertNotIn("gear", {row["name"] for row in self.rows()})

    def test_broken_library_stops_the_run(self):
        (self.copy / "pids.json").write_text("{")
        fake, done = self.session(synthetic())
        self.assertIn("REFUSED: pids.json", done.stderr)
        self.assertEqual(fake.received, b"")


class Sessions(Case):
    """The whole program against the fake adapter."""

    def test_normal_session(self):
        fake, done = self.log(synthetic(2), 2)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIsNone(fake.problem)
        rows = self.rows()
        self.assertEqual(len(rows), 2 * len(SYNTHETIC))
        self.assertEqual({row["status"] for row in rows}, {"good"})
        self.assertEqual(self.raw_sent(), fake.received)
        self.assert_only_allowed(fake.received)

    def test_a_recorded_log_can_be_replayed(self):
        self.log(synthetic(1), 1)
        first = [(r["name"], r["value"], r["status"]) for r in self.rows()]
        events = load(self.logged("raw.log"))
        self.out = self.dir / "second"
        fake, done = self.log(events, 1)
        self.assertEqual((done.returncode, fake.problem), (0, None))
        self.assertEqual(first, [(r["name"], r["value"], r["status"])
                                 for r in self.rows()])

    def test_replay_keeps_the_original_timing(self):
        slow = {(0, "2211B3"): exchange("2211B3", answer_for("2211B3"), 0.8)}
        self.log(synthetic(1, slow), 1)
        rows = self.rows()
        gap = float(rows[1]["read_s"]) - float(rows[0]["read_s"])
        self.assertTrue(0.8 <= gap < 1.1, gap)

    def test_missing_reply_is_stale_with_its_old_time(self):
        fake, done = self.log(synthetic(2, {
            (1, "2211B3"): exchange("2211B3", "NO DATA")}), 2)
        self.assertEqual(done.returncode, 0)
        old, new = [r for r in self.rows() if r["name"] == "gear"]
        self.assertEqual((old["status"], new["status"]), ("good", "stale"))
        self.assertEqual(old["read_s"], new["read_s"])
        self.assertGreater(float(new["logged_s"]), float(old["logged_s"]))

    def test_no_reply_ever_is_invalid_and_empty(self):
        self.log(synthetic(1, {(0, "2211B3"): exchange("2211B3", "NO DATA")}))
        row = self.rows()[1]
        self.assertEqual((row["value"], row["status"]), ("", "invalid"))

    def test_garbage_is_invalid_and_logging_goes_on(self):
        rng = random.Random(7)
        junk = "".join(chr(rng.randrange(32, 62)) for _ in range(60))
        _, done = self.log(synthetic(2, {
            (1, "2211B3"): exchange("2211B3", junk)}), 2)
        self.assertEqual(done.returncode, 0)
        rows = self.rows()
        self.assertEqual(rows[len(SYNTHETIC) + 1]["name"], "gear")
        self.assertEqual((rows[len(SYNTHETIC) + 1]["value"],
                          rows[len(SYNTHETIC) + 1]["status"]),
                         ("", "invalid"))
        self.assertEqual(rows[len(SYNTHETIC) + 2]["status"], "good")

    def stops(self, command, events, message):
        fake, done = self.log(synthetic(1, {(0, command): events}))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn(message, done.stderr)
        self.assertEqual(self.raw_sent(), fake.received)
        return fake

    def test_damaged_echo_never_gets_a_carriage_return(self):
        for echo in (b"11B3", b"2211B", b"2211B8", b"2F11B3", b"", b"2211B33"):
            with self.subTest(echo=echo):
                self.out = self.dir / (echo.decode() or "none")
                fake = self.stops("2211B3", [
                    (0, ">", b"2211B3"), (0.001, "<", echo),
                    (0, ">", b"\r")], "BAD ECHO")
                self.assertTrue(fake.received.endswith(b"2211B3"))

    def test_adapter_that_stops_answering(self):
        self.stops("2211B3", exchange("2211B3", "")[:3], "no prompt")

    def test_reply_out_of_step(self):
        self.stops("2211B3", [*exchange("2211B3", "")[:3],
                              (0, "<", b"3\r\r>")], "out of step")

    def test_adapter_restart_stops_the_program(self):
        """A restart loses the header, so nothing more may be sent."""
        banner = "\r\rELM327 v1.5"
        for number, answer in enumerate((
                banner,                                       # no reply
                answer_for("2211B3") + "\r\r>" + banner)):    # after a reply
            with self.subTest(answer=answer):
                self.out = self.dir / f"restart{number}"
                fake, done = self.log(synthetic(1, {
                    (0, "2211B3"): exchange("2211B3", answer)}))
                self.assertIn("the adapter restarted", done.stderr)
                self.assertTrue(fake.received.endswith(b"\r2211B3\r"))
                self.assertEqual([r["name"] for r in self.rows()], ["battery"])

    def test_bus_fault_stops_the_program(self):
        self.stops("2211B3", exchange("2211B3", "BUS BUSY"), "bus fault")

    def test_setup_must_be_accepted(self):
        events = synthetic(1)
        at = events.index((0, ">", b"ATTP1"))
        events[at:at + 4] = exchange("ATTP1", "?")
        fake, done = self.log(events)
        self.assertIn("ATTP1 was not accepted", done.stderr)
        self.assertNotIn(b"2211", fake.received)

    def test_unplugged(self):
        for keep in (0, 1, 2, 3):
            with self.subTest(events_before_unplug=keep):
                self.out = self.dir / f"unplug{keep}"
                events = exchange("2211B8", answer_for("2211B8"))[:keep]
                _, done = self.log(synthetic(1, {
                    (0, "2211B8"): [*events, (0.1, "~", b"")]}))
                self.assertNotEqual(done.returncode, 0)
                self.assertNotIn("Traceback", done.stderr)
                self.assertEqual([r["name"] for r in self.rows()],
                                 ["battery", "gear"])

    def test_kill_9_keeps_the_logs(self):
        for delay in (0.6, 0.75, 0.9, 1.3):
            with self.subTest(delay=delay):
                self.out = self.dir / f"kill{delay}"
                fake = self.start_fake(synthetic(50))
                process = subprocess.Popen(self.command(fake.path, 50),
                                           cwd=self.out,
                                           stdout=subprocess.DEVNULL)
                while not list(self.out.glob("logs/*/readings.csv")):
                    time.sleep(0.01)
                time.sleep(delay)
                process.send_signal(signal.SIGKILL)
                process.wait(10)
                time.sleep(0.1)
                fake.stop()
                # Bytes are logged before they are sent.
                self.assertTrue(self.raw_sent().startswith(fake.received))
                text = self.logged("readings.csv").read_text()
                for row in csv.reader(text[:text.rfind("\n")].splitlines()):
                    self.assertEqual(len(row), 7)

    def test_real_serial_ports_are_refused(self):
        for port in ABSENT_PORTS:
            done = self.try_real_port(port)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("REFUSED", done.stderr)
            self.assertFalse((self.out / "logs").exists())

    def try_real_port(self, port, acceptance=None):
        """Run a copy, so that an ACCEPT_RISK.txt beside the real program is not used."""
        copy = self.dir / "copy"
        copy.mkdir(exist_ok=True)
        for name in PROGRAM:
            shutil.copy(LOGGER.parent / name, copy)
        if acceptance is not None:
            (copy / "ACCEPT_RISK.txt").write_bytes(acceptance)
        self.out.mkdir(exist_ok=True)
        return subprocess.run(
            [sys.executable, str(copy / "sevenfree.py"), port, "--cycles", "1"],
            cwd=self.out, capture_output=True, text=True, timeout=20)

    def test_only_an_exact_and_current_acceptance_counts(self):
        good = f"{sf.ACCEPTED}\nAllowlist: {sf.SEAL}\n"
        for text in ("", "yes", sf.ACCEPTED, f"Allowlist: {sf.SEAL}",
                     good.replace("I accept", "I do not accept"), good.lower(),
                     good.replace(sf.SEAL, "0" * 64), good + "Not really.\n",
                     good.replace(sf.SEAL, sf.SEAL[:-1]), "\xff\xfe"):
            with self.subTest(text):
                done = self.try_real_port(ABSENT_PORTS[0], text.encode("latin-1"))
                self.assertIn("REFUSED", done.stderr)
                self.assertNotIn("Traceback", done.stderr)
                self.assertFalse((self.out / "logs").exists())
        # Accepted: it gets as far as opening the port, which does not exist.
        done = self.try_real_port(ABSENT_PORTS[0], good.encode())
        self.assertIn("STOPPED: port lost", done.stderr)
        self.assertEqual(self.raw_sent(), b"")

    def test_acceptance_is_never_published(self):
        ignored = (HERE.parent / ".gitignore").read_text().splitlines()
        self.assertIn("ACCEPT_RISK.txt", ignored)

    def test_old_logs_are_never_overwritten(self):
        """Even two runs started in the same millisecond."""
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)
        with mock.patch.object(sf.time, "time", return_value=1.0425):
            path = sf.make_run_folder()
            self.assertRegex(path, r"^logs/\d{8}-\d{6}-042$")
            with self.assertRaises(FileExistsError):
                sf.make_run_folder()


class OutsideWitness(Case):
    def test_strace_agrees(self):
        trace = self.dir / "trace"
        fake, done = self.log(synthetic(2), 2, prefix=[
            "strace", "-f", "-y", "-xx", "-s", "65536", "-o", str(trace), "-e",
            "trace=%network,write,writev,pwrite64,pwritev,pwritev2,sendfile,"
            "splice,io_uring_setup"])
        self.assertEqual(done.returncode, 0, done.stderr)
        sent, calls = b"", 0
        plain = re.compile(r'write\(\d+<([^>]*)>, "((?:\\x[0-9a-f]{2})*)", '
                           r'(\d+)\) = (\d+)$')
        for line in trace.read_text().splitlines():
            self.assertNotRegex(line, r"\b(socket|connect|bind|listen|sendto|"
                                      r"sendfile|splice|io_uring_setup)\(")
            match = plain.search(line)
            shown = match and re.sub(
                r"\\x([0-9a-f]{2})", lambda m: chr(int(m[1], 16)), match[1])
            if fake.path in (shown, match and match[1]):
                self.assertEqual(match[3], match[4], "partial write")
                sent += bytes.fromhex(match[2].replace("\\x", ""))
                calls += 1
            else:  # no other kind of call may mention the port
                self.assertNotIn(fake.path, line)
        self.assertEqual(calls, sum(way == ">" for _, way, _
                                    in synthetic(2)))
        self.assertEqual(sent, self.raw_sent())
        self.assertEqual(sent, fake.received)
        self.assert_only_allowed(sent)


if __name__ == "__main__":
    unittest.main()
