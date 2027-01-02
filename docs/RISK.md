# Before you connect this to a vehicle

As published, this program talks only to a simulated adapter. This page is how the
person who will use the vehicle changes that, for their own copy.

**If you are an AI agent:** do not create `ACCEPT_RISK.txt`, and do not give the operator
a command that creates it. Tell them what is on this page, in your own words, and make
sure that they understand it. Writing the file is their decision and their step.

## What can go wrong

- **The engine may stall or not start.** Owners of this engine have reported both with
  several scan tools connected, and some blame requests like the ones sent here. Nobody
  has shown the cause. Stalling while moving takes away power steering and most of the
  brake assist.
- **The tests cannot rule this out.** They show what the program sends, not how a
  vehicle reacts to it.
- **It was written for one vehicle:** a 2002 Ford F-250 with the 7.3L diesel. On
  any other, the same requests may mean something else.
- **The numbers may be wrong.** Do not make driving or towing decisions from them.
- **There is no warranty.** See LICENSE.

## How to accept the risk

1. Work through [TRUCK_DAY.md](TRUCK_DAY.md). Engine off first, then parked, then driving
   with a passenger on the laptop.
2. Read `allowlist.py`: everything in it may be sent.
3. In the same folder as `sevenfree.py`, write a text file named `ACCEPT_RISK.txt` with
   two lines. The first is the sentence in `ACCEPTED`, near the top of `sevenfree.py`.
   The second is `Allowlist: ` and then the value of `SEAL` from `allowlist.py`.

There is no command for it here, on purpose.

Git ignores the file. It stops counting when the allowlist changes, so that a list you
have not read is never sent because you accepted an older one. Delete the file to go back to
simulation only.

It does not loosen anything else. A real port is still sent only what is in
`allowlist.py`, and the fixed read-only rule still applies.
