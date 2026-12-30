# SPDX-License-Identifier: GPL-3.0-only
"""Run from the repo root:  python -m unittest discover -s tests -v

SEVENFREE can name another copy of the logger. The sabotage tests use that.
"""
import csv
import importlib.util
import os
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

from fake_adapter import (SYNTHETIC, FakeAdapter, answer_for, crc, exchange,
                          frame, load, synthetic)

HERE = Path(__file__).resolve().parent
LOGGER = Path(os.environ.get("SEVENFREE", HERE.parent / "sevenfree.py"))
_spec = importlib.util.spec_from_file_location("sevenfree", LOGGER)
sf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sf)

# Written out by hand, on purpose. If the logger's list changes, this must be
# changed too, in plain sight.
EXPECTED = {
    ("", "ATZ"), ("", "ATM0"), ("", "ATTP1"), ("", "ATH1"),
    ("", "ATSHC410F1"), ("", "ATRV"),
    ("C410F1", "2211B3"), ("C410F1", "2211B8"), ("C410F1", "221674"),
    ("C410F1", "221310"), ("C410F1", "221446"), ("C410F1", "221434"),
    ("C410F1", "221440"), ("C410F1", "221442"), ("C410F1", "221445"),
}
COMMANDS = {command for _, command in EXPECTED}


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

    def __init__(self):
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
    def link(self):
        path = self.dir / f"raw{random.random()}"
        raw = sf.RawLog(path)
        self.addCleanup(raw.file.close)
        link = sf.Link(MemoryPort(), raw)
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

    def test_allowlist_is_exactly_as_expected(self):
        self.assertEqual(sf.ALLOWLIST, EXPECTED)
        self.assertIs(type(sf.ALLOWLIST), frozenset)

    def test_every_allowed_pair_is_sent_exactly(self):
        for header, command in EXPECTED:
            link = self.link()
            link.send(header, command)
            self.assertEqual(link.port.written, command.encode() + b"\r")

    def test_harmful_and_near_miss_commands_are_refused(self):
        for command in ("", "\r", " ", "04", "14", "1434", "11B3", "11", "10",
                        "2701", "2F1434", "301434", "3181", "3281", "34", "36",
                        "3B1434", "0902", "03", "010C", "2211B", "2211B30",
                        "2211b3", " 2211B3", "2211B3 ", "2211B3\r", "2211B3\n",
                        "2211B3\r04", "22 11 B3", "\uff12211B3", "ATSP1",
                        "ATSP0", "ATPP00SV00", "ATMA", "ATSD00", "atz"):
            for header in ("", "C410F1"):
                self.assert_refused(header, command)

    def test_right_command_with_wrong_header_is_refused(self):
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
        return next(s for s in sf.SPECS if s.name == name)

    def test_checksum_against_published_examples(self):
        # "123456789" -> 4B is the catalogue check value for CRC-8/SAE-J1850.
        for function in (sf.crc_j1850, crc):
            self.assertEqual(function(b"123456789"), 0x4B)

    def test_values_worked_out_by_hand(self):
        want = {"battery": 12.6, "gear": 4, "slip": 5, "trans_temp": 180,
                "oil_temp": 90, "icp": 499.89, "ipr": 10.156, "map": 14.718,
                "baro": 14.718, "ebp": 14.79}
        for spec in sf.SPECS:
            reply = f"\r{answer_for(spec.command)}\r\r"
            self.assertAlmostEqual(sf.decode(spec, reply), want[spec.name], 2)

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
        self.assertEqual(rows[11]["name"], "gear")
        self.assertEqual((rows[11]["value"], rows[11]["status"]),
                         ("", "invalid"))
        self.assertEqual(rows[12]["status"], "good")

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
        for port in ("/dev/ttyUSB0", "/dev/ttyACM0", "/dev/ttyS0",
                     "/dev/pts/../ttyUSB0", "COM3", "socket://127.0.0.1:1"):
            done = subprocess.run(self.command(port, 1), cwd=self.out,
                                  capture_output=True, text=True, timeout=20)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn("REFUSED", done.stderr)
            self.assertFalse((self.out / "logs").exists())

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
        self.assertEqual(calls, 2 * (5 + 2 * len(SYNTHETIC)))
        self.assertEqual(sent, self.raw_sent())
        self.assertEqual(sent, fake.received)
        self.assert_only_allowed(sent)


if __name__ == "__main__":
    unittest.main()
