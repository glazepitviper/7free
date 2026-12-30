# SPDX-License-Identifier: GPL-3.0-only
"""Weaken the logger on purpose, and check that the other tests notice.

Each entry names a test, then damages one safeguard in a temporary copy. That
test must fail on the damaged copy and pass on an undamaged one.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = (HERE.parent / "sevenfree.py").read_text()

SABOTAGE = {
    "allowlist check removed": (
        "SendGuard.test_harmful_and_near_miss_commands_are_refused",
        "if (header, command) not in ALLOWLIST:", "if False:"),
    "allowlist compares prefixes": (
        "SendGuard.test_harmful_and_near_miss_commands_are_refused",
        "if (header, command) not in ALLOWLIST:",
        "if not any(command.startswith(c) for _, c in ALLOWLIST):"),
    "header ignored": (
        "SendGuard.test_right_command_with_wrong_header_is_refused",
        "if (header, command) not in ALLOWLIST:",
        "if command not in {c for _, c in ALLOWLIST}:"),
    "extra allowlist entry": (
        "SendGuard.test_allowlist_is_exactly_as_expected",
        '    ("", "ATRV"),\n', '    ("", "ATRV"),\n    ("C410F1", "04"),\n'),
    "type check removed": (
        "SendGuard.test_disguised_text_is_refused",
        "if type(header) is not str or type(command) is not str:",
        "if False:"),
    "confirmed header not needed": (
        "SendGuard.test_header_must_be_confirmed_by_the_adapter",
        "if header and header != self.header:", "if False:"),
    "prompt not needed": (
        "SendGuard.test_nothing_is_sent_without_a_prompt",
        "if self.dead or not self.ready or self.port.in_waiting:",
        "if self.dead:"),
    "unread input ignored": (
        "SendGuard.test_nothing_is_sent_while_input_is_unread",
        "if self.dead or not self.ready or self.port.in_waiting:",
        "if self.dead or not self.ready:"),
    "not marked busy while sending": (
        "SendGuard.test_nothing_is_sent_after_an_unfinished_command",
        "        self.ready = False\n        for part", "        for part"),
    "text after the prompt ignored": (
        "SendGuard.test_reply_must_end_at_the_prompt",
        ' or not reply.endswith(b">")', ""),
    "reply length not limited": (
        "SendGuard.test_endless_reply_is_cut_off",
        "if len(reply) > MAX_REPLY:", "if False:"),
    "sending allowed after a failure": (
        "SendGuard.test_nothing_is_sent_after_a_failure",
        "        self.dead = True\n", "        self.dead = False\n"),
    "echo not compared": (
        "Sessions.test_damaged_echo_never_gets_a_carriage_return",
        "if echo != sent or self.port.in_waiting:", "if False:"),
    "extra echoed bytes ignored": (
        "Sessions.test_damaged_echo_never_gets_a_carriage_return",
        "if echo != sent or self.port.in_waiting:", "if echo != sent:"),
    "sent bytes not logged": (
        "OutsideWitness.test_strace_agrees",
        '            self.raw.write(">", part)\n', ""),
    "real ports allowed": (
        "Sessions.test_real_serial_ports_are_refused",
        "TRUCK_APPROVED = False", "TRUCK_APPROVED = True"),
    "checksum ignored": (
        "Decoding.test_every_single_bit_error_is_caught",
        "if crc_j1850(frame[:-1]) != frame[-1]:", "if False:"),
    "stale shown as good": (
        "Sessions.test_missing_reply_is_stale_with_its_old_time",
        'old._replace(status="stale")', "old"),
    "stale given a new time": (
        "Sessions.test_missing_reply_is_stale_with_its_old_time",
        'old._replace(status="stale")',
        'old._replace(status="stale", time=now)'),
    "bus faults ignored": (
        "Sessions.test_bus_fault_stops_the_program",
        'if "BUS" in reply or "FB ERROR" in reply:', "if False:"),
    "adapter restart ignored": (
        "Sessions.test_adapter_restart_stops_the_program",
        'if "ELM327" in reply:', "if False:"),
}


def run_test(source, name):
    with tempfile.TemporaryDirectory() as folder:
        copy = Path(folder) / "sevenfree.py"
        copy.write_text(source)
        return subprocess.run(
            [sys.executable, "-m", "unittest", f"test_sevenfree.{name}"],
            cwd=HERE, env={**os.environ, "SEVENFREE": str(copy)},
            capture_output=True, text=True, timeout=120)


class Sabotage(unittest.TestCase):
    def test_each_sabotage_is_caught(self):
        with ThreadPoolExecutor(4) as pool:
            # The same tests must pass on an undamaged copy.
            controls = {test: pool.submit(run_test, SOURCE, test)
                        for test in {entry[0] for entry in SABOTAGE.values()}}
            damaged = {name: pool.submit(run_test, SOURCE.replace(old, new),
                                         test)
                       for name, (test, old, new) in SABOTAGE.items()}
        for test, job in controls.items():
            with self.subTest(control=test):
                self.assertEqual(job.result().returncode, 0,
                                 job.result().stderr)
        for name, (test, old, _) in SABOTAGE.items():
            with self.subTest(name):
                self.assertEqual(SOURCE.count(old), 1, "pattern is out of date")
                done = damaged[name].result()
                self.assertNotEqual(done.returncode, 0, f"NOT CAUGHT by {test}")
                self.assertRegex(done.stderr, r"(?m)^(FAIL|ERROR): test_")


if __name__ == "__main__":
    unittest.main()
