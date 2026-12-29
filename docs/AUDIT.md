# Audit guide

The claim to check: **this program can send nothing except the 15 entries in
`ALLOWLIST`, each followed by one carriage return.**

## Every serial write

| Where | What it writes |
|---|---|
| `sevenfree.py:116`, `self.port.write(part)` in `Link.send()` | The command, then a carriage return if the echo matched |

There is no other. Check with:

```bash
grep -nE 'write|serial\.|send\(' sevenfree.py
```

The other writes in that list go to files: the raw log (lines 82, 85, called
from 115 and 124) and the CSV (244, 272).

`send()` is called from two places: line 162 with a constant from `SETUP`, and
line 216 with an entry from `SPECS`. Neither uses input from the user, a file or
the network. `send()` does not trust them anyway: it checks every pair.

Inside pyserial 3.5, `serialposix.py:621` makes the actual write. Its
`cancel_read` and `cancel_write` write to internal pipes, not to the port, and
are never called here.

## Effects that are not writes

- Opening the port sets the DTR and RTS lines and discards waiting input. Some
  adapters may reset on this. No byte is sent.
- `ATZ` resets the adapter. `ATM0` stops it saving settings.
- The adapter sends the truck only what follows a non-`AT` command. It also
  acknowledges replies on the bus by itself, which is normal for J1850 PWM.

## Suggested order

0. Work in your own clone, so nothing you break matters.
1. Read `ALLOWLIST`. Is each entry something you accept? Its sources are in
   [SOURCES.md](SOURCES.md).
2. Read `send()` and `check_echo()`, about 40 lines.
3. Run the grep above.
4. Run the tests, then try [BREAK_IT.md](BREAK_IT.md).

## What the tests show

| Safeguard | Test |
|---|---|
| The list is exactly as expected | `test_allowlist_is_exactly_as_expected` |
| Anything else is refused | `test_harmful_and_near_miss...`, `test_random_input` (20,000 tries, new seed each run) |
| Right command, wrong header | `test_right_command_with_wrong_header...` |
| Damaged command never carried out | `test_damaged_echo_never_gets_a_carriage_return` |
| Adapter restarts mid-request | `test_adapter_restart_stops_the_program` |
| Bytes really sent, seen from outside | `test_strace_agrees` |
| The tests themselves work | `test_sabotage.py`: 17 kinds of damage, each caught by a named test |

## What the tests do not prove

- **Anything about the truck.** All replies are SYNTHETIC. Whether the PCM
  answers, and whether any formula is right, is unknown.
- **That connecting is harmless.** Owners report stalls and no-starts with scan
  tools connected to these trucks. The cause is unproven.
- **That these requests are reads on this PCM.** `22` means "read" in SAE J2190,
  and a gauge maker publishes six of the nine. `2211B8` and `221442` rest on
  forum posts; `2211B3` also appears in a copy of a later Ford manual. See
  [SOURCES.md](SOURCES.md).
- **That the adapter sends what it echoes.** A faulty adapter could do both
  differently.
- **That a real adapter echoes in time.** If it does not, the logger stops
  safely but is useless with that adapter.
- **That every adapter restart is noticed.** A restart loses the header and
  protocol. The logger stops when it sees the start-up banner. A restart that
  prints none would go unnoticed, and later requests would use the adapter's
  default header.
- **How a real reply looks.** The layout and lengths are assumptions. If they
  are wrong, readings show as invalid and the raw log holds the evidence.
- **That logs survive a power cut.** Only `kill -9` was tested.
- **That someone could not edit the source.** The guard stops mistakes, not an
  author who wants to remove it. Review every change to `ALLOWLIST`, `send()`
  and `TRUCK_APPROVED`.
- **Python, pyserial, the operating system and USB drivers.** They are trusted.
  strace checks what leaves the program, not what the driver then does.
