# Truck day

**Not approved for use. The program refuses real serial ports.** This is a draft
for review.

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
- Never use another scan app at the same time or "just to compare".

## Before the day

- [ ] Every request in `ALLOWLIST` approved, and the approval committed
- [ ] This laptop detects the adapter (OBDLink SX) when it is plugged in by USB
- [ ] The SX plugs straight into the truck, with no extension or splitter. Its
      pins are straight and clean. With a meter: 2 and 10 are not connected to
      each other or to 4, 5 or 16
- [ ] All tests pass on this laptop
- [ ] Battery charged, tested, and its voltage noted
- [ ] You know which fuse feeds the OBD port, from the owner's manual. Forum
      posts disagree on the number
- [ ] Hydra position noted. Change it only with the key off
- [ ] Parked outdoors where a truck that will not start is no problem
- [ ] A second person and another way home

## Step 1: key on, engine off

1. Start and stop the engine once with nothing connected. Note how it behaves.
2. Key off. Unplug the Edge. You now have no EGT reading.
3. Plug in the adapter. Key on, engine off. Any new warning light? Stop.
4. Run the logger for 5 cycles. Stop. Key off. Read the raw log.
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

1. Adapter plugged in, logger **not** running: idle for 10 minutes.
2. Logger running: idle for 30 minutes.
3. Any stumble, stall, warning light or gauge flicker: stop, and do not go on to
   step 3. Keep the logs.

## Step 3: slip check

Foot hard on the brake, engine idling, clear space ahead. Select Drive for a few
seconds. `slip` should be close to the engine speed on the tachometer. If it is
about 2.4 times too high or low, the formula is wrong.

## Step 4: driving log

- [ ] Steps 1 to 3 done with no trouble, on a different day
- [ ] A passenger runs the laptop, and it is secured
- [ ] Quiet roads. No towing, no hard pulls: there is no EGT reading
- [ ] Hydra in position 00. This runs whatever program is in the PCM. If the Edge
      was not returned to stock, that is an Edge tune, not stock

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
