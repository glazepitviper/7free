# Truck day

**As published, the program refuses real serial ports.** The owner enables them in
their own copy, for their own truck. Nothing here has been tried on a truck yet.

All nine requests are tested together. If something goes wrong, stop for the day.
Splitting the list to find the cause comes later, and needs a code change.

## Never

- Never open the Edge's programming menu, including "Return to Stock", while a
  Hydra chip is fitted. Edge's 15001 manual says not to stack chips. An older
  manual for its sister model, the 15000, warns that programming with a plug-on
  chip fitted may permanently damage the PCM. The 15001 manual suggests Return to
  Stock for a no-start after programming. That advice assumes no chip. Do not
  follow it here.
- Never connect the Edge to its Fusion PC software while the PCM holds an Edge
  tune. The manual says to return to stock first.
- Never jump start the truck with the Edge plugged in. Edge says it may permanently
  damage the Edge, which may hold the only copy of the stock program.
- Never use the Edge's "Clear DTCs" option for this work.
- Never connect the Hydra's USB cable for this work.
- Never drive during steps 1 to 3 below. Never operate the laptop while driving.
- Never run two programs or two devices on the OBD port at the same time.
- Never plug in the adapter, or start or restart the logger, while moving.

## Before the day

- [ ] The copy is branch `dev`, and every request in its `ALLOWLIST` is approved
- [ ] This laptop detects the adapter (OBDLink SX) when it is plugged in by USB
- [ ] The SX plugs straight into the truck, with no extension or splitter. Its
      pins are straight and clean. With a meter: 2 and 10 are not connected to
      each other or to 4, 5 or 16
- [ ] All tests pass on this laptop, **before** the next item. One of them checks that
      real ports are refused, so the suite fails afterwards
- [ ] `TRUCK_APPROVED` set to `True` in this copy only. `git diff` shows that one line
      and nothing else. Do not commit it
- [ ] Nothing else on the laptop talks to the adapter. On Linux,
      `systemctl is-active ModemManager` should not say `active`: it can send its own
      commands to serial devices
- [ ] Batteries healthy and charged
- [ ] You know which fuse feeds the OBD port, from the owner's manual. Forum
      posts disagree on the number
- [ ] Hydra in position 04, and left there for every test. The owner describes it as
      stock; what is loaded there has not been checked. If it is ever changed (key
      off only), start again from step 1
- [ ] Parked outdoors where a truck that will not start is no problem
- [ ] A second person and another way home

## Step 1: key on, engine off

1. Key off. Unplug the Edge. You now have no EGT reading.
2. Start the engine with nothing connected, idle for 2 minutes, and stop it. Note
   how it behaves. This is what later steps are compared with.
3. Plug in the adapter. Key on, engine off. Any new warning light? Stop.
4. Run the logger for 30 seconds. Ctrl-C. Key off. Read the raw log: did every
   request get an answer?
   The adapter's echo passed a check by hand over USB, but this is the logger's
   first run with it. If the logger stops with `BAD ECHO` during setup, no
   request has reached the truck. Do not retry. Unplug the adapter and keep the
   log.
5. Compare with what is expected:

| Reading | Key on, engine off |
|---|---|
| battery | close to a meter at the battery, slightly lower |
| map, baro, ebp | about 14.7 at sea level, less at altitude, within 0.5 of each other |
| icp | about 0 |
| oil_temp, trans_temp | close to air temperature after a night parked. C and F! |
| slip | about 0 |

6. Unplug the adapter. Start the engine. Same as before? If not, stop here.

## Step 2: parked, idling

Transmission in Park, parking brake on, wheels chocked.

1. **Adapter only.** Adapter plugged in, logger **not** running: start the engine,
   idle for 2 minutes, key off.
2. **Logger first, 3 times.** Key on, log for 30 seconds, start the engine while
   still logging, idle for 2 minutes. Ctrl-C, key off.
3. **Engine first, 3 times.** Start the engine, then the logger. Idle for 2 minutes
   while logging. Ctrl-C, key off.
4. Any no-start, stumble, stall, warning light or gauge flicker: stop, unplug the
   adapter, and do no more that day. Keep the logs.

Cranking may dip the voltage enough to restart the adapter. The logger then ends with
`STOPPED`. If the engine itself behaves normally, that is a logger result, not a truck
fault. Write it down. Key off before trying again.

Six clean starts only rule out a frequent problem. They do not show that a stall
cannot happen on the road.

## Step 3: slip check

Foot hard on the brake, engine idling, clear space ahead. Select Drive for a few
seconds. `slip` should be close to the engine speed on the tachometer. If it is
about 2.4 times too high or low, the formula is wrong.

## Step 4: driving log

- [ ] Steps 1 to 3 done with no trouble, on a different day
- [ ] A passenger runs the laptop, and it is secured
- [ ] Unused roads or private property, slowly. No towing, no hard pulls: there is no
      EGT reading
- [ ] Hydra still in position 04
- [ ] Logger started while parked, and seen to be logging, before moving off

Three drives of at least 15 minutes. If the logger stops, leave it stopped until the
truck is parked.

**If the engine stalls while moving:** hold the wheel firmly, because steering
gets heavy. Brake with one steady push, not by pumping. Steer to a safe place.
Shift to Neutral and try a restart if it is safe. The passenger pulls the
adapter out. Do not plug it back in.

## It won't start or acts strange

1. Key off. **Unplug the adapter.**
2. Wait 30 seconds. Try again.
3. Note what it does: does it crank? Are the wait-to-start and theft lights
   normal? Does the tachometer move while cranking?
4. Check battery voltage. Below about 12.2 V, charge it first. Before any jump
   start, unplug the Edge too.
5. No power at the OBD port or in the cab: check that port's fuse.
6. Hydra: key off, and check its position. Its maker says most problems after
   fitting come from dirty contacts or poor seating at the PCM connector. Key off
   and battery disconnected before touching it.
7. Still wrong: get a diesel shop with a Ford scan tool. Tell them about the
   Hydra and the Edge. Ask them **not** to reprogram the PCM before they have
   understood both.

Do not: clear codes, use the Edge to "return to stock", or reconnect the adapter
to see whether it happens again. Keep the logs and write down the order of
events.
