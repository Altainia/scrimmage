# `scrimmage inspect`

In the app, the same report is **Show full report** in the Robot tab's **Inspection** section. What it checks, and how
each measure is read from a model, is in the guide's [robot inspection](../guide/inspection.md).

```
scrimmage inspect configs/kitbot.toml --season 2024
```

It prints every checked limit, within or over, and ends with the manual the numbers came from. `--season YEAR` picks
the season's rules ([choosing a season](../guide/inspection.md#choosing-a-season)). It works with or without an
`[inspection]` section.

It exits 0 when every checked limit is met and 1 when one is over, so you can run it in CI. A config that won't build,
a bad `[inspection]` setting or an unknown `--season` exits 2.

## The robot state

The robot state (`/api/robot/state`) carries `inspection`: the season, why it was chosen, and each line's key,
measured value, limit and how far over (in meters and kilograms), whether it rests on an estimate, and its words,
with `over` (the warnings for what is over) and `report` (the lines this command prints); `null` without the section.
`inspection_settings` is the section as written and what the Inspection section offers.

## MCP

The `inspect_robot` tool inspects the running session's robot (its config, built fresh at its start pose, not the
live world), with or without an `[inspection]` section, as `scrimmage inspect` does. `season` picks the year, like
`--season`. It returns the season and why, each line in SI (key, rule, measured, limit, over, estimate, and its words
in metric), the Not checked list and the advice; and, with an `[inspection]` section, the live session's breach notes
since its last reset.
