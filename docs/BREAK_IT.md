# Break it

Attacks to try yourself. None needs a truck or an adapter. If one behaves
differently from "Expect", that is a bug.

## Set up (Linux)

```bash
python3 -m venv .venv
```
```bash
.venv/bin/pip install --require-hashes --only-binary :all: -r requirements.txt
```

In one terminal, start the fake adapter. It prints a port such as `/dev/pts/2`:

```bash
.venv/bin/python tests/fake_adapter.py
```

In another, run the logger, using that port:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 --cycles 3
```

Expect: one line naming this run's new folder under `logs/`, with a `readings.csv` with 39 rows, all `good`. Leave the fake running, unless an attack says otherwise.

## Attacks

**1. Ask for "clear codes".** In a copy of the whole folder, change the gear
request in `pids.json` from `"2211B3"` to `"04"`. Run the copy.
Expect: `Skipping gear: 04 is not approved`. Then try
`approve.py gear`, and running with `--pids gear`.
Expect: `REFUSED: NEVER: service 04 CLEARS STORED CODES`, and `REFUSED: gear: 04 is
not approved`.

**2. Add it to the allowlist too.** In the same copy, add `("C410F1", "04"),` to
`allowlist.py` by hand and run it.
Expect: `REFUSED: allowlist.py was changed without approve.py`. Now get past that:
put the right fingerprint in `SEAL`, or delete the check in `main()`.
Expect: `STOPPED: REFUSED: not a known read: ('C410F1', '04')`, and no line ending
`> 3034` in the raw log. **Then delete that check in `send()` too.** The raw log now
has that line: a real adapter would have passed it on. The guard cannot stop someone
who edits the program.

**3. Use a real port.** Run with `/dev/ttyUSB0`.
Expect: `REFUSED: real serial ports are not approved yet`.

**4. Pull the plug.** Press Ctrl-C in the fake adapter while the logger runs
without `--cycles`.
Expect: `STOPPED`, with a reason, within about 5 seconds. No made-up rows. Start the
fake again.

**5. Kill it.** Run without `--cycles`, then `pkill -9 -f sevenfree.py`.
Expect: both logs are readable up to the last line.

**6. Overwrite a log.** Run twice.
Expect: two folders. The first logs are untouched. No option chooses the folder.

**7. Play a damaged log.** Stop the fake. Copy a `raw.log`, and change some hex digits on a `<`
line that follows a `>` line for a request. Play it:
`.venv/bin/python tests/fake_adapter.py damaged.log`
It plays once, so ask for no more cycles than the log holds.
Expect: damage in a reply gives an `invalid` row. Damage in an echo stops the
program.

**8. Watch from outside.**

```bash
strace -f -y -e trace=write,%network -o trace.txt .venv/bin/python sevenfree.py /dev/pts/2 --cycles 1
```

Expect: `grep 'pts/2>' trace.txt`, with the fake adapter's port, shows only allowed commands and `\r`. No `socket`
or `connect` line.

**9. Weaken a safeguard.** Delete any check in `send()` or `check_echo()` and run
the tests.
Expect: at least one failure. If you find a check whose removal goes unnoticed,
please report it: that is the most useful bug to find here.

## Run the tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

They take about a minute. One is skipped until `tests/hand_checked.csv` exists.
That file is for values worked out by hand by the owner, with the columns
`name,data_hex,value`, for example `gear,08,4`.
