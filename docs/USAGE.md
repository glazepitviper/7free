# Using sevenfree.py

As published, the logger refuses real serial ports. It opens pseudo-terminals
(`/dev/pts/N`), such as the one the fake adapter provides. For a real adapter, read
[RISK.md](RISK.md) first.

## Set up (Linux)

From the repository folder:

```bash
python3 -m venv .venv
```
```bash
.venv/bin/pip install --require-hashes --only-binary :all: -r requirements.txt
```

## Command line

    sevenfree.py [-h] [--baud {38400,115200}] [--cycles CYCLES]
                 [--pids NAME,NAME | --set NAME] port

| Parameter | Required | Default | What it does |
|---|---|---|---|
| `port` | yes | | Serial port of the adapter. Anything that does not resolve to `/dev/pts/N` needs [RISK.md](RISK.md). |
| `--baud` | no | `115200` | Port speed: `38400` or `115200`. It makes no difference to the fake adapter. The logger never changes the speed stored in the adapter. |
| `--cycles` | no | `0` | How many times to read the chosen list. `0` means until Ctrl-C. Do not use a negative number: the adapter is set up, but nothing is read. |
| `--pids` | no | all that may be sent | Read only these entries of `pids.json`: names with commas and no spaces. |
| `--set` | no | | Read only the entries in this set of `sets.json`. Not with `--pids`. |
| `-h`, `--help` | no | | Print the usage and exit. |

No option adds a request or turns off a check. What can be sent is fixed in
`allowlist.py` for a truck, and by a fixed read-only rule in simulation. To add a request or change a formula, see [PIDS.md](PIDS.md).

## Examples

First start the fake adapter in its own terminal. It prints the port to use. Its
data is SYNTHETIC (invented).

```bash
.venv/bin/python tests/fake_adapter.py
```

The examples use `/dev/pts/2`; use the port it printed. It keeps answering, so one
fake adapter serves any number of runs.

Three cycles, then exit:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 --cycles 3
```

Run until Ctrl-C:

```bash
.venv/bin/python sevenfree.py /dev/pts/2
```

Only gear and slip:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 --pids gear,slip --cycles 3
```

A named set:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 --set towing --cycles 3
```

To watch an engine start and stop, start the fake adapter with `--engine`. It repeats
a SYNTHETIC start, idle, stop and key off every 26 seconds:

```bash
.venv/bin/python tests/fake_adapter.py --engine
```

Battery voltage only. Setup still runs, but nothing is sent to the truck:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 --pids battery --cycles 3
```

At the other speed:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 --baud 38400 --cycles 3
```

To replay an earlier run, start the fake adapter with its raw log, using
that run's folder name. A replay is a fixed script and plays once: choose the same
PIDs as that run, and no more cycles than the log holds:

```bash
.venv/bin/python tests/fake_adapter.py logs/RUN/raw.log
```

Then, in the other terminal:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 --cycles 3
```

## Timing the USB link

`bench_latency.py PORT` measures whether the computer's low-latency setting speeds up
the adapter. **Unplug the adapter from the vehicle first**: it needs only USB. It sends
adapter commands only, and needs [RISK.md](RISK.md) like any real port. On macOS the port is
named like `/dev/cu.usbserial-...`. The logger itself does not use the setting yet: faster replies mean more
requests per second than has been tried on a truck.

## What a run does

1. Waits for the adapter to be silent, then sends `ATZ`, `ATM0`, `ATTP1`,
   `ATH1` and `ATSHC410F1`.
2. Reads the battery voltage, then the chosen PIDs in turn (every permitted entry in
   `pids.json`, unless you chose), changing the adapter's header when needed, no more than one full cycle every 0.5 s.
3. Prints any entries it skips, what it reads and the run's folder at the start, then only engine
   events while it works. To watch:
   `tail -f logs/RUN/readings.csv`

## Output

Each run makes its own folder under `logs/`, in the folder you start the logger
from. The name is the local start time, `YYYYMMDD-hhmmss-mmm`, ending in
milliseconds. The date is only in that name, so mind it when sharing logs.

Three files in it:

- `raw.log`: every byte both ways. See [RAW_LOG.md](RAW_LOG.md).
- `events.csv`: engine starts and stops. See [ENGINE.md](ENGINE.md).
- `readings.csv`: one row per item per cycle.

| Column | Meaning |
|---|---|
| `logged_s` | When the row was written, in seconds on the monotonic clock. Not a time of day. |
| `name` | `battery`, or the entry's name in `pids.json` |
| `value` | Decoded value. Empty if there is none. |
| `unit` | Unit of the value |
| `read_s` | When the value was read, on the same clock |
| `source` | Header and request sent |
| `status` | `good`: just read. `stale`: no answer, so the last good value and its `read_s` are repeated. `invalid`: a bad reply, or no answer and no earlier value. |

`battery` is the adapter's own reading, in volts.

How far each reading has been checked on a truck: [VALIDATION.md](VALIDATION.md).

To sum up one or more runs, without a truck or adapter:

```bash
.venv/bin/python check_log.py logs/RUN/raw.log
```

## How a run ends

| What you see | Exit code | Meaning |
|---|---|---|
| nothing more | 0 | `--cycles` reached, or Ctrl-C |
| `REFUSED: this is a real serial port ...` | 1 | `port` is not a pseudo-terminal, and there is no current `ACCEPT_RISK.txt` |
| `STOPPED: ...` | 1 | A safety check failed, or the port was lost. The reason follows. |
| `PermissionError` or `FileExistsError` traceback | 1 | The run's folder could not be created. Nothing was sent. |
| `REFUSED: allowlist.py was changed ...` | 1 | Its entries do not match its seal. Nothing was sent. |
| `REFUSED: pids.json: ...` | 1 | The library has a mistake, named in the message. Nothing was sent. |
| `REFUSED: ... is not approved`, `... is not in pids.json`, `sets.json: ...` | 1 | A choice that cannot be used. Nothing was sent. |
| usage message | 2 | A wrong or missing parameter |
