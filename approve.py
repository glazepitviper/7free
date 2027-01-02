#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Approve or revoke requests for the truck. This is the only program that writes allowlist.py.

    approve.py                   list the library and what is approved
    approve.py NAME              approve the request of one pids.json entry
    approve.py --revoke REQUEST  take a request off the list

Simulation needs no approval. It never opens a serial port. See docs/PIDS.md.
"""
import argparse
import os
import sys

import sevenfree as sf

ALLOWLIST_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "allowlist.py")

# Why a request is refused. SAE J2190 (1993), and OBD-II for 04 and 08.
HARMFUL = {
    "04": "CLEARS STORED CODES", "08": "controls outputs",
    "11": "RESETS THE MODULE", "14": "CLEARS STORED CODES",
    "27": "unlocks security", "2F": "controls outputs",
    "30": "controls outputs", "31": "starts a routine",
    "32": "stops a routine", "34": "starts a download",
    "36": "transfers data", "3B": "WRITES MEMORY",
}


def verdict(spec, allowed):
    if not sf.can_only_read(spec.header, spec.command):
        service = spec.command[:2]
        why = HARMFUL.get(service, "is not a read this program allows")
        return f"NEVER: service {service} {why}"
    if (spec.header, spec.command) in allowed:
        return "approved"
    return "not approved"


def render(entries, names):
    lines = []
    for header, command in sorted(entries):
        note = f"  # {names[command]}" if command in names else ""
        lines.append(f'    ("{header}", "{command}"),{note}\n')
    return ('# SPDX-License-Identifier: GPL-3.0-only\n'
            '"""Everything the logger may send to a truck, as (header, command).\n\n'
            'Written by approve.py. Do not edit by hand: the logger refuses to '
            'start if\nthe entries do not match SEAL. Header "" is for the '
            'adapter itself.\n"""\n'
            "ALLOWLIST = frozenset({\n" + "".join(lines) + "})\n"
            f'SEAL = "{sf.fingerprint(entries)}"\n')


def save(entries, library):
    names = {spec.command: name for name, (spec, _) in library.items()}
    new = ALLOWLIST_FILE + ".new"
    with open(new, "w", encoding="ascii") as file:
        file.write(render(entries, names))
    os.replace(new, ALLOWLIST_FILE)


def approve(name, library, allowed, ask=input):
    """Return the new allowlist, or exit without changing anything."""
    if name not in library:
        sys.exit(f"{ascii(name)} is not in pids.json")
    spec, entry = library[name]
    state = verdict(spec, allowed)
    for key, value in entry.items():
        print(f"  {key:12} {ascii(value)}")
    print(f"  {'status':12} {state}")
    if state != "not approved":
        sys.exit(0 if state == "approved" else f"REFUSED: {state}")
    print("This lets the logger send it to a REAL TRUCK.")
    print("This is a read. That does not prove this PCM takes it calmly.")
    if spec.header != sf.FORD:
        print(f"It also needs the adapter command ATSH{spec.header}.")
    if ask(f"Type {spec.command} to approve it: ") != spec.command:
        sys.exit("Not approved. Nothing changed.")
    return allowed | {(spec.header, spec.command), ("", "ATSH" + spec.header)}


def revoke(command, allowed):
    header = sf.header_for(command)
    if (header, command) not in allowed:
        sys.exit(f"{ascii(command)} is not an approved vehicle request")
    left = allowed - {(header, command)}
    if header != sf.FORD and header not in {h for h, _ in left}:
        left -= {("", "ATSH" + header)}  # nothing uses that header now
    return left


def main():
    parser = argparse.ArgumentParser(description="Approve requests")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("name", nargs="?")
    group.add_argument("--revoke", metavar="REQUEST")
    args = parser.parse_args()

    if sf.fingerprint(sf.ALLOWLIST) != sf.SEAL:
        sys.exit("REFUSED: allowlist.py was changed by hand. Look at `git diff "
                 "allowlist.py`, then restore it with git.")
    try:
        library = sf.load_library()
    except sf.LibraryError as error:
        sys.exit(f"REFUSED: {error}")
    if args.revoke:
        entries = revoke(args.revoke, sf.ALLOWLIST)
    elif args.name:
        if not sys.stdin.isatty():
            sys.exit("REFUSED: a person must approve this at a terminal")
        entries = approve(args.name, library, sf.ALLOWLIST)
    else:
        for name, (spec, entry) in library.items():
            checked = "verified" if entry.get("verified") is True else "unverified"
            print(f"{name:14} {spec.command:8} {checked:11} "
                  f"{verdict(spec, sf.ALLOWLIST)}")
        return
    save(entries, library)
    print("allowlist.py updated. Review `git diff allowlist.py`, then commit.")


if __name__ == "__main__":
    main()
