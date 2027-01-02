# Checking readings on a truck

One truck, one setup. Nothing here is a promise for any other vehicle.

A request can be harmless and wrong, or right and risky. So each has two scores, kept in
`pids.json` and written like `S0/A1`.

| Stability | To reach it |
|---|---|
| S0 | Simulation, or not yet enough on a truck |
| S1 | Parked: a baseline without the logger; 30 s with the key on and engine off; 3 engine starts with the logger already running; 3 with the engine started first. 2 min idle each |
| S2 | 3 slow, unloaded drives of 15 min or more, with a passenger on the laptop |
| S3 | 20 engine starts and 10 hours of driving, over 2 weeks or more |
| X | Trouble seen |

| Accuracy | To reach it |
|---|---|
| - | Never collected |
| A0 | It answers, and the raw bytes are kept |
| A1 | Right at a known state, and moves the right way |
| A2 | Agrees with another tool, or a known state, at 2 well-separated points |
| A3 | Agrees with an independent physical measurement at 2 points |

- No driving or towing decision from a reading below A3.
- Changing the truck, adapter, chip position, tune or **list of requests** puts S back to
  S0 for the whole list. Changing a formula puts A back to A0 for that reading, and old
  logs can be checked again at once.
- No trouble in a few starts is weak evidence. After 3 clean starts, the true rate could
  still be as high as 63% per start (95% confidence). After 20, 14%.

## Trying new requests: three stages

Never try a new request with the engine running. Do the stages on separate visits, in this
order. Each must be clean before the next is approved.

| Set | Requests | Why in this stage |
|---|---|---|
| `stage1` | rpm, speed, pedal, iat, tcc_command | Most wanted. All but the last are standard OBD-II |
| `stage2` | pulse_width, mass_fuel, volume_fuel, manifold_temp, pcm_voltage, coolant_raw, output_speed, line_pressure | Published for this engine, or reported by its owners |
| `stage3` | pedal_volts_raw, trans_temp_sensor, iat_sensor, fuel_level, pedal_ford | Long shots and fallbacks. Skip any that an earlier stage made needless |

For each stage:

1. Approve each request with `approve.py NAME`, then accept the new list: [RISK.md](RISK.md).
2. Key on, engine **off**: `sevenfree.py PORT --set stage1 --cycles 60`. In stage 1, press
   the pedal slowly to the floor and back, twice.
3. Any light, gauge flicker or odd noise: stop, key off, unplug. See
   [TRUCK_DAY.md](TRUCK_DAY.md).
4. Key off. Sum it up: `check_log.py logs/RUN/raw.log`. `silent` in every row means that the
   PCM does not answer that request: revoke it. `bad` shows the first raw reply, which may
   only mean that the length in `pids.json` is wrong.
5. Clean? Then the S1 steps with the list you mean to use from now on.

What to expect with the engine off: rpm and speed 0; pedal low, rising smoothly and back; iat and
manifold_temp near air temperature after a night parked; tcc_command 0; fuel readings 0 or
steady.

## Results so far

Session 1: nine requests together, adapter OBDLink SX, tuner unplugged. About 11 min
parked over several runs, one drive of 34 min, 2 engine starts while logging.

- **Trouble on the truck:** none seen.
- **Trouble with the adapter:** it stopped answering once, parked. The logger stopped as
  designed. Plugging it in again fixed it. Cause unknown.
- **Stability: still S0.** No baseline was recorded, and there were 2 of the 3 starts with the
  logger first and 1 of the 3 with the engine first.
- About 4,300 of each request were sent. Each was answered, except with the key off (for one
  run, inferred from where the replies stop) or when a run was cut short. No reply had a
  bad checksum.

| Reading | Score | Evidence | Next step |
|---|---|---|---|
| slip | S0/A1 | Near 0 in 26 steady spells in 3rd and 4th gear; large when stopped in gear | Compare with the tachometer, held on the brake in gear |
| icp | S0/A1 | 0 with the engine off, rises with load | Another tool, at 2 points |
| ipr | S0/A1 | Moves with icp | Another tool, at 2 points |
| map | S0/A1 | Within 0.5 psi of baro with the engine off, rises with load | Another tool under boost |
| ebp | S0/A1 | Same | Another tool |
| gear | S0/A0 | Shows 1 to 4 on a drive, and 1 in Park | Selector in 1, then 2 |
| baro | S0/A0 | Steady | Compare with a barometer |
| oil_temp | S0/A0 | One point, close to another tool | A cold engine, then a second warm point |
| trans_temp | S0/A0 | Answers, warms up on a drive | Same |
| battery | S0/A0 | About 1 V above another tool | A meter at the OBD port |

## Left out on purpose

These are on the lists that were searched, but are for parts that a 7.3L does not have or
for other modules: FICM voltages (`2209CE`, `2209CF`, `2209D0`), variable turbo (`22096D`),
fan speed (`22099F`), converter torque (`2209CB`), injection timing (`2209CC`), fuel pump duty
(`221672`), misfire counters (`22160E` to `221617`), 6.0L ICP volts (`2216AD`), ABS readings (`223987`,
`223A51`, `223201`), throttle plate (`22091A`, `22093C`), cylinder head temperature (`221624`, `221685`),
knock (`220404`), tank pressure (`221639`) and tyre pressures (`222813` to `222816`). Also left
out: gear ratio (`22163B`), because gear already answers; second intake sensors (`2216A8`, `2203CA`), because
manifold_temp is published for this engine; and `221E1C`, another Ford's transmission temperature.

Boost, exhaust gauge pressure and the difference between them need no request.
`check_log.py` works them out from map, baro and ebp.

Still wanted, with no request found: desired ICP. EGT is not on OBD on this truck.
