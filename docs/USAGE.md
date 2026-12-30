# Using sevenfree.py

**Simulation only.** The logger refuses real serial ports. It opens
pseudo-terminals (`/dev/pts/N`), such as the one the fake adapter provides.

## Set up (Linux)

From the repository folder:

```bash
python3 -m venv .venv
```
```bash
.venv/bin/pip install --require-hashes --only-binary :all: -r requirements.txt
```

## Command line

    sevenfree.py [-h] [--baud {38400,115200}] [--cycles CYCLES] port

| Parameter | Required | Default | What it does |
|---|---|---|---|
| `port` | yes | | Serial port of the adapter. For now it must resolve to `/dev/pts/N`. |
| `--baud` | no | `115200` | Port speed: `38400` or `115200`. It makes no difference to the fake adapter. The logger never changes the speed stored in the adapter. |
| `--cycles` | no | `0` | How many times to read the whole list. `0` means until Ctrl-C. Do not use a negative number: the adapter is set up, but nothing is read. |
| `-h`, `--help` | no | | Print the usage and exit. |

No option adds a request or turns off a check. What can be sent is fixed in
`ALLOWLIST` in the source.

## Examples

First start the fake adapter in its own terminal. It prints the port to use. Its
data is SYNTHETIC (invented).

```bash
.venv/bin/python tests/fake_adapter.py
```

The examples use `/dev/pts/2`; use the port it printed. Restart the fake adapter
before each run, because it plays its script once. It holds 1000 cycles; a run
that goes past them ends with `STOPPED`.

Three cycles, then exit:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 --cycles 3
```

Run until Ctrl-C:

```bash
.venv/bin/python sevenfree.py /dev/pts/2
```

At the other speed:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 --baud 38400 --cycles 3
```

To replay an earlier run, start the fake adapter with its raw log, using
that run's folder name. Ask for no more cycles than the log holds:

```bash
.venv/bin/python tests/fake_adapter.py logs/RUN/raw.log
```

Then, in the other terminal:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 --cycles 3
```

## What a run does

1. Waits for the adapter to be silent, then sends `ATZ`, `ATM0`, `ATTP1`,
   `ATH1` and `ATSHC410F1`.
2. Reads ten items in turn, no more than one full cycle every 0.5 s.
3. Prints the run's folder at the start, then nothing while it works. To watch:
   `tail -f logs/RUN/readings.csv`

## Output

Each run makes its own folder under `logs/`, in the folder you start the logger
from. The name is the local start time, `YYYYMMDD-hhmmss-mmm`, ending in
milliseconds. The date is only in that name, so mind it when sharing logs.

Two files in it:

- `raw.log`: every byte both ways. See [RAW_LOG.md](RAW_LOG.md).
- `readings.csv`: one row per item per cycle.

| Column | Meaning |
|---|---|
| `logged_s` | When the row was written, in seconds on the monotonic clock. Not a time of day. |
| `name` | The item, from the table below |
| `value` | Decoded value. Empty if there is none. |
| `unit` | Unit of the value |
| `read_s` | When the value was read, on the same clock |
| `source` | Header and request sent |
| `status` | `good`: just read. `stale`: no answer, so the last good value and its `read_s` are repeated. `invalid`: a bad reply, or no answer and no earlier value. |

| name | unit | request |
|---|---|---|
| `battery` | V (the adapter's own reading) | `ATRV` |
| `gear` | gear | `2211B3` |
| `slip` | rpm | `2211B8` |
| `trans_temp` | F | `221674` |
| `oil_temp` | C | `221310` |
| `icp` | psi | `221446` |
| `ipr` | % | `221434` |
| `map` | psi, absolute | `221440` |
| `baro` | psi, absolute | `221442` |
| `ebp` | psi, absolute | `221445` |

The vehicle requests, formulas and units are UNVERIFIED on a truck. See
[SOURCES.md](SOURCES.md).

## How a run ends

| What you see | Exit code | Meaning |
|---|---|---|
| nothing more | 0 | `--cycles` reached, or Ctrl-C |
| `REFUSED: real serial ports are not approved yet` | 1 | `port` is not a pseudo-terminal |
| `STOPPED: ...` | 1 | A safety check failed, or the port was lost. The reason follows. |
| `PermissionError` or `FileExistsError` traceback | 1 | The run's folder could not be created. Nothing was sent. |
| usage message | 2 | A wrong or missing parameter |
