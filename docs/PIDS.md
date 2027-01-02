# PIDs: the library and the allowlist

| File | Question it answers | How it changes |
|---|---|---|
| `pids.json` | What do we know about a request? | Edit it |
| `allowlist.py` | What may be sent to a truck? | Only with `approve.py` |
| `sets.json`, `--pids` | What do I want this run? | Edit it, or type it |

The library and the choice never give permission. A choice only narrows what may be
sent.

**Simulation needs no approval.** On a pseudo-terminal (the fake adapter) the logger
may send any request that passes the fixed rule below, so a new entry can be tried at
once. On any other port it may send only what is in `allowlist.py`. Do not connect a
pseudo-terminal to a real adapter, with `socat` for example: the logger would take the
truck for a simulation.

- **No choice:** the logger reads every library entry that may be sent to this port,
  in file order, and says which ones it skips.
- **`--pids gear,slip` or `--set towing`:** it reads just those, in that order. An
  unknown or unapproved name stops the run before anything is sent.

Battery voltage is always read. Fewer PIDs do not raise the rate above twice a
second, which is a fixed limit, but they do put less traffic on the truck's bus.

`sets.json` maps a set's name to a list of PID names. `towing` and `injection` are
examples to change as you like. `stage1` to `stage3` are the order for trying new
requests on a truck: see [VALIDATION.md](VALIDATION.md).

## An entry

```json
"slip": {
  "description": "Torque converter slip",
  "request": "2211B8",
  "bytes": 2, "scale": 0.25, "offset": 0,
  "unit": "rpm", "low": 0, "high": 6000,
  "stability": "S0", "accuracy": "A1",
  "evidence": "Forum only",
  "sources": ["https://..."],
  "note": ""
}
```

- `value = raw * scale + offset`, where `raw` is the `bytes` data bytes read as one
  unsigned number, high byte first.
- A value outside `low` to `high` is not believable, and is logged as `invalid`.
- `stability` and `accuracy` are the scores in [VALIDATION.md](VALIDATION.md). The logger
  does not use them, nor `description`, `evidence`, `sources` and `note`. They are for
  people.
- The program picks the header: `C410F1` for service `22`, and `616AF1` for the four
  standard requests: `010C` (engine speed), `010D` (road speed), `010F` (intake air) and
  `0111` (pedal). Battery voltage comes from the adapter, not from a
  truck request, so it is in the program and not here.

Changing a formula, unit or range needs no approval. Changing a `request` means
that it no longer matches the allowlist, so on a truck it is skipped until approved.

## Approving a request for the truck

List everything and its state:

```bash
python3 approve.py
```

Approve one entry. It shows the entry and asks you to type the request:

```bash
python3 approve.py slip
```

Approving any of those four also approves `ATSH616AF1`, the adapter command for their
header. It goes when the last request that needs it is revoked.

Take a request off the list:

```bash
python3 approve.py --revoke 2211B8
```

Then review `git diff allowlist.py` and commit it. Use `.venv/bin/python` in place of
`python3` if pyserial is only installed there. Approval does not enable real serial
ports: see [RISK.md](RISK.md). It also changes the seal, so the risk must be accepted again.

## What stops a harmful request

1. **The fixed rule** in `send()`. A vehicle request must have header `C410F1` and be
   `22` plus one four-digit identifier. `22` is the "read" service. The only
   exceptions are `010C`, `010D`, `010F` and `0111` with header `616AF1`, written out one by one. Clearing codes
   (`04`, `14`), resets (`11`) and memory writes (`3B`) are refused even if they are
   on the allowlist. `approve.py` applies the same rule and says what the service does.
2. **The allowlist**, on every port that is not a pseudo-terminal. Exact matches only.
3. **The seal.** `allowlist.py` holds a fingerprint of its entries. If they differ,
   the logger will not start.

The seal catches accidents: a hand edit or a bad merge. It is not a lock against
someone who means to get round it, who could recompute it. To lock the file
itself on the computer used with a truck:

| | Lock | Unlock |
|---|---|---|
| macOS | `chflags uchg allowlist.py` | `chflags nouchg allowlist.py` |
| Linux | `sudo chattr +i allowlist.py` | `sudo chattr -i allowlist.py` |

While it is locked, `approve.py` fails, and so does a `git pull` or branch switch that
changes the file.

None of this shows that a well-formed read is harmless to this PCM. Some owners
report stalls after adding service `22` requests.
