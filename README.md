# 7free

A read-only OBD logger for the 2002 Ford F-250 with the 7.3L diesel. Later,
perhaps, an in-cab display.

**Status: in development. A first version has logged one truck, parked and on one
drive, with no trouble seen. That is one vehicle and a few engine starts, not proof that
it is safe. As published, it refuses real serial ports.**

"Read-only" means that the program can send a truck only the exact requests listed in
`allowlist.py`. See:

- [USAGE.md](docs/USAGE.md): how to run it, parameters and output
- [RISK.md](docs/RISK.md): read before connecting it to any vehicle
- [PIDS.md](docs/PIDS.md): the library of requests and formulas, and how to approve one
- [VALIDATION.md](docs/VALIDATION.md): how readings are checked on a truck, and results so far
- [ENGINE.md](docs/ENGINE.md): how engine starts and stops are worked out
- [DESIGN.md](docs/DESIGN.md): how it works
- [SOURCES.md](docs/SOURCES.md): the adapter commands, the read service and the header
- [BREAK_IT.md](docs/BREAK_IT.md): attacks to try, and how to run the tests
- [TRUCK_DAY.md](docs/TRUCK_DAY.md): draft checklist for the first real use

Licence: GPL-3.0.
