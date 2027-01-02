# Design

7free logs engine and transmission data from a 2002 Ford F-250 7.3L diesel. It
only reads. Reading means sending a request, so the design is mostly about
controlling what gets sent.

**Status: simulated proof of concept. Not ready for use on a vehicle.**

## Shape

    allowlist (in code) -> send() -> serial port -> adapter -> truck
                                          |
    CSV <- decode + check <- reply  <-----+--> raw log (every byte, both ways)

The logger is one Python file, kept simple, one thread, one dependency (pyserial,
pinned by hash). No network code or plugins. `pids.json` describes requests and
formulas; `allowlist.py` says what may be sent to a truck. See [PIDS.md](PIDS.md).

## The send path

`send(header, command)` is the only function that writes to the port.

1. **Exact match, and a fixed rule.** Unless the port is a pseudo-terminal (the fake
   adapter), the pair must be in the constant table in `allowlist.py`. No prefixes or
   case changes. Whatever that table says, and in simulation too, a vehicle request must also be service `22` (read)
   with one identifier, or exactly `010C`, `010D`, `010F` or `0111` (engine speed, road speed, intake air, pedal).
2. **Header check.** The adapter must have confirmed that header. A read cannot
   go out under the wrong one. When the header is changed, the old one stops
   counting at once, and the new one counts only after the adapter says `OK`.
3. **Wait for the prompt.** An ELM327 is interrupted by characters sent while it
   is busy, so nothing is sent before `>` arrives.
4. **Echo check.** The command goes out *without* its carriage return. The
   adapter echoes each character. Only if the echo matches exactly is the
   carriage return sent.

Step 4 matters because of the neighbours of a read request. If `221434` lost its
first two characters it would become `1434`, a "clear codes" service. The ELM327
acts only on a carriage return, and drops an unfinished line after about 20
seconds.

Any failure in steps 1 to 4: log it, send nothing more, exit with an error.

After a failed echo, a fragment may remain in the adapter. The first command of
every run is an `AT` command, whose letters are not valid hex, so a leftover
fragment turns it into an error rather than a request.

## What may be sent

Setup, in this order:

| Command | Purpose |
|---|---|
| `ATZ` | Reset to defaults |
| `ATM0` | Memory off, so the adapter saves nothing |
| `ATTP1` | Use J1850 PWM only; never search |
| `ATH1` | Show header and checksum in replies |
| `ATSHC410F1` | Header for Ford reads |

Polling: `ATRV` (voltage at the adapter), then each entry in `pids.json` that may be sent,
or those chosen with `--pids` or `--set`. The header is `C410F1`, or `616AF1` for
the four service `01` requests. `ATSH616AF1` and `ATSHC410F1` switch between them, only when the
next request needs it. The whole list is polled at most twice a second.
Sources: [SOURCES.md](SOURCES.md) and `pids.json`.

**No vehicle request is fully verified.** As published, the program refuses any port
that is not a pseudo-terminal until the person using it has written `ACCEPT_RISK.txt`
by hand. There is no flag. The file is never published, and
stops counting when the allowlist changes. See [RISK.md](RISK.md). How far each
reading has been checked: [VALIDATION.md](VALIDATION.md).

Never to be added: clearing codes, actuator or self tests, memory writes,
security access, downloads, module reset, or mode 09 (blamed by some owners for
stalling these trucks; unproven).

## Readings

Each has a name, value, unit, monotonic time, source request and status.

| Status | Meaning |
|---|---|
| good | Decoded from the reply to this request |
| stale | No reply this time. Shows the last good value with its **original** time |
| invalid | No good value yet, or the reply was malformed or out of range. No value |

A reply counts as good only if all of these hold: the header is from the PCM to
us (or is the standard `41 6B 10`), the service byte is `62` (or `41`), the request is echoed, the length is right, the
J1850 checksum is correct, and the value is physically possible. The program
computes the checksum itself, so it also catches damage on the USB side.

## Files written

- **Raw log:** one line per chunk of bytes: monotonic time, direction, hex.
  Bytes to be sent are logged *before* the write.
- **CSV:** one row per reading.
- **Events:** one row per change of engine state. See [ENGINE.md](ENGINE.md).

All are flushed after every line. A killed process loses at most the line being
written. A power cut may lose more, because flushing does not force the disk.
Times are monotonic, so log files contain no calendar date. Each run's folder
name does: the local date and time it started. Logs stay out of git.

## When something goes wrong

| Event | Response |
|---|---|
| No reply, `NO DATA` | Reading becomes stale; carry on |
| Garbage reply | Reading becomes invalid; carry on |
| No prompt within 5 s | Exit |
| Wrong echo, refused command | Exit |
| Setup command not accepted | Exit |
| Adapter reports a bus fault | Exit: it usually means a wiring problem |
| Adapter restarts (banner seen) | Exit: its header and protocol are lost |
| Adapter unplugged | Exit. No reconnect: start it again by hand |

## Testing without a truck

A fake adapter on a pseudo-terminal replays raw logs with their original timing.
Run by hand without a log, it answers any
request. Invented data is labelled SYNTHETIC. The tests cover refused commands, garbage,
timeouts, unplugging, `kill -9`, damaged echoes and random input to `send()`. A
sabotage test weakens the guard and checks that the suite then fails. strace
independently records every write, and those bytes must match both the raw log
and the allowlist.

## What this cannot prove

- That the PCM answers these requests, or that the formulas are right.
- That connecting an adapter will not upset the engine. Owners have reported
  stalls with several scan tools. Hence engine off first, then parked, then
  driving.
- That the adapter transmits exactly what it echoes.
- That the adapter leaves pin 13, used for reprogramming, alone. The adapter plugs
  in directly with all 16 pins fitted, so the allowlist is the only barrier here.
