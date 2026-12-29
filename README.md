# 7free

A read-only OBD logger for the 2002 Ford F-250 with the 7.3L diesel. Later,
perhaps, an in-cab display.

**Status: works against a simulated adapter only. It has never been connected to a
vehicle, and refuses real serial ports.**

"Read-only" means that the program can send only the exact requests listed in
its source code. See:

- [USAGE.md](docs/USAGE.md): how to run it, parameters and output
- [DESIGN.md](docs/DESIGN.md): how it works
- [SOURCES.md](docs/SOURCES.md): where each request comes from
- [AUDIT.md](docs/AUDIT.md): every serial write, and what is not proven
- [BREAK_IT.md](docs/BREAK_IT.md): attacks to try, and how to run the tests
- [TRUCK_DAY.md](docs/TRUCK_DAY.md): draft checklist for the first real use

Licence: GPL-3.0.
