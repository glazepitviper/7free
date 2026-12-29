# Sources for the allowlist

Where each of the 15 entries comes from. These sources say what a request is meant
to do. None shows how this truck's PCM responds: that is still untested.

## Adapter commands

From the [ELM327 datasheet](https://cdn.sparkfun.com/assets/learn_tutorials/8/3/ELM327DS.pdf)
(ELM327DSI). An adapter that imitates an ELM327 may differ.

| Command | Meaning | Pages |
|---|---|---|
| `ATZ` | Reset all | 9, 27 |
| `ATM0` | Do not remember the last protocol | 9, 19 |
| `ATTP1` | Try protocol 1, J1850 PWM. Without an `A` it does not search | 10, 25-27 |
| `ATH1` | Show headers and checksum in replies | 10, 17 |
| `ATSHC410F1` | Set the three header bytes | 10, 24, 38 |
| `ATRV` | Read the adapter's input voltage | 9, 23 |

Protocol 0 (automatic) is avoided because a search ignores the header we set and
sends its own `01 00` request (page 36).

## Truck requests

`2211B3` is service `22` plus the identifier `11B3`.

- **Service `22`**, request data by identifier: SAE J2190 (June 1993), section 5.10
  and Appendix A. The appendix also lists the services that are not reads.
- **Header `C410F1`**: `10` is the PCM and `F1` the scan tool. ScanGauge uses it for
  the 7.3L [1]. It also starts the scan tool commands in a transcribed 1995 Mustang
  shop manual [2]. The same header carries output tests there, so the header does
  not make a request safe. The service does.

| Request | Reading | Source | Strength |
|---|---|---|---|
| `221674` | Transmission temperature | [1], [3] | Gauge maker, for the 7.3L |
| `221310` | Oil temperature | [1] | Gauge maker, for the 7.3L |
| `221446` | Injection control pressure | [1] | Gauge maker, for the 7.3L |
| `221434` | Injection pressure regulator | [1] | Gauge maker, for the 7.3L |
| `221440` | Manifold pressure | [1] | Gauge maker, for the 7.3L |
| `221445` | Exhaust back pressure | [1] | Gauge maker, for the 7.3L |
| `2211B3` | Gear | [3], [4] | Ford manual copy, other model years; forum |
| `2211B8` | Converter slip | [5] | Forum only |
| `221442` | Barometric pressure | [4] | Forum only |

This table covers the requests, not the formulas. Every formula is unverified.

1. [ScanGauge, 7.3L diesel](https://www.scangauge.com/x-gauge-commands/7-3l-diesel/).
   Its TXD value is the header and request joined together.
2. [Notes transcribing a 1995 Mustang manual](https://github.com/twhitehead/notes-obd2elm327edb)
3. [Copy of a 2003/2004 Ford manual's identifier list](https://carloop.github.io/community/documents/200304PIDs.pdf),
   not authenticated
4. [Forum list of 7.3L identifiers](https://www.ford-trucks.com/forums/showthread.php?p=16005729)
5. [Forum post on slip](https://www.ford-trucks.com/forums/showthread.php?p=14593947)
