# SPDX-License-Identifier: GPL-3.0-only
"""Everything the logger may send to a truck, as (header, command).

Written by approve.py. Do not edit by hand: the logger refuses to start if
the entries do not match SEAL. Header "" is for the adapter itself.
"""
ALLOWLIST = frozenset({
    ("", "ATH1"),
    ("", "ATM0"),
    ("", "ATRV"),
    ("", "ATSHC410F1"),
    ("", "ATTP1"),
    ("", "ATZ"),
    ("C410F1", "2211B3"),  # gear
    ("C410F1", "2211B8"),  # slip
    ("C410F1", "221310"),  # oil_temp
    ("C410F1", "221434"),  # ipr
    ("C410F1", "221440"),  # map
    ("C410F1", "221442"),  # baro
    ("C410F1", "221445"),  # ebp
    ("C410F1", "221446"),  # icp
    ("C410F1", "221674"),  # trans_temp
})
SEAL = "bb75c07f320c38440af50976538a1fb8640fdd676f54ca222ffd4f5da30ad019"
