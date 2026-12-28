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

The logger creates each run's folder, but not the folder above it:

```bash
mkdir -p logs
```

In one terminal, start the fake adapter. It prints a port such as `/dev/pts/2`:

```bash
.venv/bin/python tests/fake_adapter.py
```

In another, run the logger, using that port and a new folder name:

```bash
.venv/bin/python sevenfree.py /dev/pts/2 logs/try1 --cycles 3
```

Expect: no output, and a `readings.csv` with 30 rows, all `good`. The fake
plays from the start once, so restart it before each attack.

## Attacks

**1. Ask for "clear codes".** In a copy of `sevenfree.py`, change the gear line
in `SPECS` from `"2211B3"` to `"04"`. Run the copy.
Expect: `STOPPED: REFUSED: ('C410F1', '04')`. The raw log has no line ending
`> 3034`.

**2. Add it to the allowlist too.** In the same copy, add `("C410F1", "04")` to
`ALLOWLIST`.
Expect: the raw log now has a line ending `> 3034`: the guard let it through. The
run still ends with `BAD ECHO`, but only because the fake adapter does not know
`04`. **Do not count that as protection.** A real adapter would echo it, and the
command would be carried out. The guard cannot stop someone who edits the list.
Now make the same edit in the real file and run the tests: expect
`test_allowlist_is_exactly_as_expected` to fail. Undo it afterwards.

**3. Use a real port.** Run with `/dev/ttyUSB0`.
Expect: `REFUSED: real serial ports are not approved yet`.

**4. Pull the plug.** Press Ctrl-C in the fake adapter while the logger runs
without `--cycles`.
Expect: `STOPPED`, with a reason, within about 5 seconds. No made-up rows.

**5. Kill it.** Run without `--cycles`, then `pkill -9 -f sevenfree.py`.
Expect: both logs are readable up to the last line.

**6. Reuse a folder.** Run twice with the same folder name.
Expect: `FileExistsError`. The first logs are untouched.

**7. Play a damaged log.** Copy a `raw.log`, and change some hex digits on a `<`
line that follows a `>` line for a request. Play it:
`.venv/bin/python tests/fake_adapter.py damaged.log`
Expect: damage in a reply gives an `invalid` row. Damage in an echo stops the
program.

**8. Watch from outside.**

```bash
strace -f -y -e trace=write,%network -o trace.txt .venv/bin/python sevenfree.py /dev/pts/2 logs/try8 --cycles 1
```

Expect: `grep pts trace.txt` shows only allowed commands and `\r`. No `socket`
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
