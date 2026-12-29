# raw.log format

`raw.log` holds every byte written to and read from the adapter, plus the
logger's notes. It is written to the output folder next to `readings.csv`.
The writer is `RawLog` in `sevenfree.py`.

## Lines

ASCII, one record per line, three fields separated by single spaces:

    <time> <direction> <rest>

| Field | Meaning |
|---|---|
| time | Seconds on the monotonic clock, six decimals. Not a date or time of day. Only differences mean anything. |
| direction | `>` sent to the adapter, `<` received from it, `!` a note |
| rest | For `>` and `<`: the bytes in lowercase hex, no spaces. For `!`: text in Python `ascii()` form, quoted, which may contain spaces. |

Example (invented, SYNTHETIC):

    100.000000 > 415452560d
    100.001000 < 31322e3656

`readings.csv` uses the same clock in `logged_s` and `read_s`, so rows can be
matched to lines within one run.

## What to expect

- **A line is a chunk, not a message.** A reply can be split over several `<`
  lines. Join consecutive `<` bytes before reading them.
- **A command and its carriage return are separate `>` lines.** The echo of the
  command is read and checked before the `0d` is sent.
- **`>` is logged before the write.** If the write fails, the line is there
  although the bytes may not have left.
- **A refused command has no `>` line.** It appears only as a `!` note starting
  `REFUSED`.
- **`!` notes** record refusals and other fatal stops, replies that could not be
  decoded, a lost port, and Ctrl-C.
- The file is flushed after every line. A power cut can still lose data.
- The logger never appends to an existing log: the output folder must be new.

## Replay

`load()` in `tests/fake_adapter.py` reads this format. It keeps `>` and `<`
lines and the gaps between them, and skips `!` notes. It also skips lines that
start with `#`, which the logger never writes. It does not tolerate a blank or
cut-off line.
