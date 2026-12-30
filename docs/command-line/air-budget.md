# The air budget (command line)

`scrimmage air` counts how many times a robot's cylinders can fire: from the tanks alone, and in a match with the
compressor. The app doesn't show it yet ([#176](https://github.com/Altainia/scrimmage/issues/176)). The air model and its numbers are on the
[pneumatics](../guide/pneumatics.md) page.

FRC teams often work out by hand how many times their cylinders can fire in a match. `scrimmage air` does that
sum for a robot config:

```bash
scrimmage air examples/blocks/pneumatic/arm-standin.toml
```

The pneumatic example's robot (one 3/4 in bore, 8 in stroke cylinder named `lift`, and the default air) prints:

```
Working pressure 60 psi; the switch stops the compressor at 115 psi.
Free air for one cycle (extend and retract):
  lift: 0.597 L
Stored air above the working pressure: 4.30 L
Cycles from the tanks alone: 7
Compressor air in a 150 s match: 13.2 L
Cycles per match, tanks and compressor: 29
UNCALIBRATED: estimates (compressor flow, pressure switch points, tank volume, dead volume); see docs/guide/pneumatics.md.
```

The tanks' 4.30 L pay for 4.30 / 0.597, about 7 cycles, and with the compressor's 13.2 L, (4.30 + 13.2) / 0.597,
about 29. The cycle counts are whole cycles, rounded down (4.8 shows as 4): a fifth extend would start below the
working pressure and push weaker, so it isn't counted. The stock cylinder (1-1/16 in bore, 6 in stroke) takes 0.889 L
a cycle: 4 from the tanks, 19 in a match.

- **Free air** is air measured at the atmosphere's pressure, the way compressors and tanks are rated.
- **One cycle** is one extend and one retract, each side filled all the way to the working pressure. The piston's side
  starts empty (at the atmosphere), so filling it to 60 psi takes 60 + 14.7 psi worth of air. The dead volume is
  already at the atmosphere, so it takes only the 60.
- **Stored air** is what the tanks hold between the switch's top (115 psi) and the working pressure: below the
  working pressure, the cylinders push weaker.
- **The compressor's air** is its flow halfway between the switch points, for the whole match.
- `--match-seconds 135` (say) changes the match length.

It is a quick sum, not a run: a real cylinder whose valve switches before the stroke ends uses less than a full
cycle, and a run that starts at 120 psi has a little more than the budget counts. That is why the pneumatic example's
test lifts its arm 10 times on the tanks where the budget says 7; its README compares the two.
