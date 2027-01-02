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
PROGRAM = ("sevenfree.py", "allowlist.py", "approve.py", "pids.json",
           "sets.json", "engine.py", "check_log.py",
           "bench_latency.py")
SOURCE = {name: (HERE.parent / name).read_text() for name in PROGRAM}

SABOTAGE = {
    "allowlist check removed": (
        "SendGuard.test_harmful_and_near_miss_commands_are_refused",
        "if not self.simulated and (header, command) not in ALLOWLIST:", "if False:"),
    "allowlist compares prefixes": (
        "SendGuard.test_harmful_and_near_miss_commands_are_refused",
        "if not self.simulated and (header, command) not in ALLOWLIST:",
        "if not any(command.startswith(c) for _, c in ALLOWLIST):"),
    "header ignored": (
        "SendGuard.test_right_command_with_wrong_header_is_refused",
        "if not self.simulated and (header, command) not in ALLOWLIST:",
        "if command not in {c for _, c in ALLOWLIST}:"),
    "every port taken for a simulation": (
        "SendGuard.test_a_real_port_gets_only_the_approved_list",
        'return type(path) is str and os.path.realpath(path).startswith("/dev/pts/")',
        "return True"),
    "unapproved reads offered for a truck": (
        "SendGuard.test_a_real_port_gets_only_the_approved_list",
        "and (simulated or (header, command) in ALLOWLIST))", "and True)"),
    "harmful requests offered in simulation": (
        "SendGuard.test_simulation_needs_no_approval_but_still_only_reads",
        "return (can_only_read(header, command)\n", "return (True\n"),
    "extra allowlist entry": (
        "SendGuard.test_allowlist_is_sealed_and_only_reads",
        '    ("", "ATRV"),\n', '    ("", "ATRV"),\n    ("C410F1", "04"),\n'),
    "fixed rule removed": (
        "SendGuard.test_fixed_rule_holds_even_if_the_list_is_bad",
        "if not can_only_read(header, command):", "if False:"),
    "fixed rule ignores the header": (
        "SendGuard.test_fixed_rule_holds_even_if_the_list_is_bad",
        "return header == FORD and bool(", "return bool("),
    "fixed rule accepts any service": (
        "SendGuard.test_fixed_rule_holds_even_if_the_list_is_bad",
        '"22[0-9A-F]{4}", command', '"[0-9A-F]+", command'),
    "fixed rule accepts longer requests": (
        "SendGuard.test_fixed_rule_holds_even_if_the_list_is_bad",
        "re.fullmatch(\"22", "re.match(\"22"),
    "any service 01 request allowed": (
        "SendGuard.test_fixed_rule_holds_even_if_the_list_is_bad",
        "if (header, command) in GENERIC_READS:",
        'if header == GENERIC and command.startswith("01"):'),
    "refused header switch ignored": (
        "SendGuard.test_header_is_unknown_until_a_switch_is_accepted",
        '            if lines != ["OK"]:\n', "            if False:\n"),
    "old header trusted after a switch": (
        "SendGuard.test_header_is_unknown_until_a_switch_is_accepted",
        'if command.startswith("ATSH"):', "if False:"),
    "reply from another module accepted": (
        "Decoding.test_bad_generic_replies_are_never_values",
        "if frame[start:data] != expected:", "if False:"),
    "old engine speed believed": (
        "EngineStates.test_silence_is_never_called_a_stop",
        '        if status != "good":\n', "        if False:\n"),
    "one odd reading changes the engine state": (
        "EngineStates.test_one_or_two_odd_readings_change_nothing",
        "CONFIRM = 3 ", "CONFIRM = 1 "),
    "slowing down taken for cranking": (
        "EngineStates.test_slowing_down_is_not_cranking",
        'if self.known in ("off", "cranking") else self.state', ""),
    "seal not checked by the logger": (
        "Approving.test_hand_edited_allowlist_stops_everything",
        "    if fingerprint(ALLOWLIST) != SEAL:", "    if False:"),
    "unapproved requests not skipped": (
        "Approving.test_harmful_library_request_is_not_sent",
        "if may_send(spec.header, spec.command, simulated):", "if True:"),
    "unapproved requests can be chosen": (
        "Choosing.test_unapproved_pid_cannot_be_chosen",
        "if not may_send(spec.header, spec.command, simulated):", "if False:"),
    "choice of PIDs ignored": (
        "Choosing.test_only_the_chosen_pids_are_sent",
        'names = args.pids.split(",")', "names = list(library)"),
    "harmful requests can be approved": (
        "Approving.test_harmful_requests_can_never_be_approved",
        "if not sf.can_only_read(spec.header, spec.command):", "if False:"),
    "approval without typing the request": (
        "Approving.test_approval_needs_a_person_and_the_exact_request",
        'to approve it: ") != spec.command:', 'to approve it: ") is None:'),
    "approval without a person": (
        "Approving.test_approval_needs_a_person_and_the_exact_request",
        "if not sys.stdin.isatty():", "if False:"),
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
        "if not simulated and not risk_accepted():", "if False:"),
    "any acceptance file will do": (
        "Sessions.test_only_an_exact_and_current_acceptance_counts",
        'return lines == [ACCEPTED, f"Allowlist: {SEAL}"]', "return True"),
    "acceptance of an old list still counts": (
        "Sessions.test_only_an_exact_and_current_acceptance_counts",
        'return lines == [ACCEPTED, f"Allowlist: {SEAL}"]',
        "return lines[:1] == [ACCEPTED]"),
    "real ports allowed in the latency test": (
        "Latency.test_real_ports_need_acceptance",
        "if not sf.is_simulated(name) and not sf.risk_accepted():", "if False:"),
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


def run_test(name, old="", new=""):
    with tempfile.TemporaryDirectory() as folder:
        for file, text in SOURCE.items():
            (Path(folder) / file).write_text(text.replace(old, new) if old
                                             else text)
        copy = Path(folder) / "sevenfree.py"
        return subprocess.run(
            [sys.executable, "-m", "unittest", f"test_sevenfree.{name}"],
            cwd=HERE, env={**os.environ, "SEVENFREE": str(copy)},
            capture_output=True, text=True, timeout=120)


class Sabotage(unittest.TestCase):
    def test_each_sabotage_is_caught(self):
        with ThreadPoolExecutor(4) as pool:
            # The same tests must pass on an undamaged copy.
            controls = {test: pool.submit(run_test, test)
                        for test in {entry[0] for entry in SABOTAGE.values()}}
            damaged = {name: pool.submit(run_test, test, old, new)
                       for name, (test, old, new) in SABOTAGE.items()}
        for test, job in controls.items():
            with self.subTest(control=test):
                self.assertEqual(job.result().returncode, 0,
                                 job.result().stderr)
        for name, (test, old, _) in SABOTAGE.items():
            with self.subTest(name):
                self.assertEqual(sum(text.count(old)
                                     for text in SOURCE.values()), 1,
                                 "pattern is out of date")
                done = damaged[name].result()
                self.assertNotEqual(done.returncode, 0, f"NOT CAUGHT by {test}")
                self.assertRegex(done.stderr, r"(?m)^(FAIL|ERROR): test_")


if __name__ == "__main__":
    unittest.main()
