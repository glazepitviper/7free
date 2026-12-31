# Engine starts and stops

OBD here is request and reply: the truck does not announce that the engine started.
`engine.py` works it out from engine speed (`rpm`, request `010C`). It sends nothing and
never touches the serial port.

**Tested with SYNTHETIC data only.** Whether this truck answers `010C`, and what it
reports while cranking, is unknown.

## States

| State | Meaning |
|---|---|
| `unknown` | No usable reply. The key is off, or the connection is lost. It cannot tell which. |
| `off` | 0 rpm, and the PCM answers: key on, engine not turning |
| `cranking` | Above 0 and below 400 rpm, and it was not running before |
| `running` | 400 rpm or more |

A change counts after three readings in a row, so one odd reading does nothing.
Cranking is short, so there one reading is enough. After running, a low speed is the
engine slowing down, not cranking.

## events.csv

| Column | Meaning |
|---|---|
| `logged_s` | When the change was confirmed, on the same clock as `readings.csv` |
| `since_s` | When it was first seen. Use this as the time of the event. |
| `event` | See below |
| `state` | The new state |
| `rpm` | Engine speed when confirmed. Empty if there was no reply. |
| `battery` | Voltage at that time, as a second clue |

| Event | Meaning |
|---|---|
| `seen` | First known state, or the same state again after a silence |
| `cranking` | The starter began turning the engine |
| `started` | It was off or cranking, and now runs |
| `no_start` | It was cranking, and is now off |
| `stopped` | It was running, and is now at 0 rpm: switched off, or stalled |
| `no_reply` | Replies ended. **Not proof that the engine stopped.** |

## Know this when reading them

- **Turning the key off will probably show as `no_reply`, not `stopped`,** if the PCM
  goes quiet before it reports 0 rpm. Battery voltage helps: a charging alternator
  holds it higher than a resting battery.
- `started` or `stopped` can follow a silence. Then it happened somewhere in the
  silence, before `since_s`.
- A stop and restart within about 1.5 seconds is missed. So is a short crank, but the
  `started` is still recorded.
- If the adapter reports a bus fault when the key is turned off, the logger stops.
  Whether that happens on this truck is unknown.
- With `rpm` left out of `--pids` or the set, there are no events.

## Changing the thresholds

400 rpm and three readings are guesses. Both are constants at the top of `engine.py`.
Change them, then apply them to a run already recorded, without a truck:

```bash
python3 engine.py logs/RUN/readings.csv
```

It prints a new events table. The recorded files are not changed.
