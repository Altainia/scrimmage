# Aiming tables: `scrimmage launcher aim`

The command line is the only way to make an aiming table ([#174](https://github.com/Altainia/scrimmage/issues/174)).
The range itself is described in the guide's [test range](../guide/test-range.md).

An aiming table gives the wheel speed and hood angle that put a ball through a goal from each distance, so your
robot code can look them up:

```sh
scrimmage launcher aim configs/fastmode_range.toml --goal hub_blue --distances 1.5:6.0:0.25 --csv aim.csv \
    --java src/main/java/frc/robot/AimTable.java --java-class frc.robot.AimTable
```

| option | meaning |
|---|---|
| `config` | a robot config with a `[range]` and a `[shooter]` (with `fit`, the table's shots are the [Bench fit's](../reference/range-file.md#a-bench-fit-as-the-shooter), within its wheel speeds; with `launcher_part`, the [idea's own fit's](../reference/range-file.md#bench-ideas-at-the-ends-of-the-path)) |
| `--goal` | the range's goal to aim at (its name in the range file) |
| `--distances FROM:TO:STEP` | robot center to goal center, meters, both ends included (500 at most) |
| `--hood-step DEG` | hood angles tried every DEG (default 2) |
| `--csv FILE` | also write the table as CSV |
| `--java FILE --java-class pkg.Name` | also write it as a Java class (the two go together) |

For each distance it finds a wheel speed and hood angle whose ball, fed at the entry, crosses the goal's rim height
**descending at the goal's center**, using the launcher model's own wheel and the flight model. It uses the
assembled robot's launcher height and forward offset from its center; the robot is taken as stationary and the path
unobstructed (the rim and funnel are not modeled), so it is an estimate and is marked `UNCALIBRATED`. The table is a
fixed-size set of rows `{distance, wheel_rps, hood_deg, flight_s, apex}`.

- **Unreachable distances** are marked: a CSV row with `status` = `unreachable` and no values, a comment in the Java
  table (the row is left out), and a warning (for a level goal, with the reachable range). If none of the requested
  distances is reachable the command is an error. Ask for 1 to 6 m and you get the reachable part.
- **Rows follow the previous row.** Several wheel speeds and hood angles can reach one distance. The first row takes
  the steepest solution; each later row takes the solution **closest to the row before it** (wheel speed and hood angle
  together), so the table is smooth to interpolate between.
- `flight_s` is the time from the exit to the rim-height crossing; the robot code can use it to lead a moving shot.
- **A launcher on a turret** (the stock `turret` part, [parts.md](../reference/parts.md#turret)) is measured with the turret at 0.
  A turret near the robot's middle moves the launcher only a little as it turns, which is small next to the shot's
  distance.
- A table takes several minutes for a long list of distances.

## A goal that isn't level

A goal that isn't level (its `tilt_deg` isn't 0: the 2024 SPEAKER, entered going up under its hood; a slot in a
wall) is aimed at its **scoring surface** instead. A level goal such as the hub is aimed as above, unchanged.

- The robot stands on the goal's **approach line**: back from the goal's center along the level part of the scoring
  surface's normal (the side a piece comes from), facing the goal. `--distances` is measured along it.
- A row's ball crosses the opening's center **from the side it is entered**, at least its radius inside the opening,
  and touches none of the range's `[[obstacle]]` boxes, elements or other goals' plates (nor, with its center, the
  goal's own plates) on the way in. A shot that would go through a hood roof, or clip its front edge, isn't offered.
- The first row of a goal entered going up takes the **lowest apex** that scores (the steepest, as for the hub, would
  go up into a roof), peaking at least 0.10 m above the opening's center (`UPWARD_APEX_MARGIN`, below), so the ball
  is still rising as it crosses. Later rows follow the row before, as above.
- `flight_s` is the time to that crossing; `apex` is the flight's highest point as if nothing stopped it.
- A table of 5 distances takes about 10 s: a path doesn't depend on the distance, so each hood angle's paths are
  flown once, on a coarse wheel-speed grid, and only until they're back down past the opening's height.
- The ball still flies unobstructed after it crosses: what it hits inside the goal isn't modeled.

## A piece shooter

A piece shooter (`[shooter] kind = "piece"`, [a piece shooter](../reference/range-file.md#a-piece-shooter-a-note)) is aimed the same way at a goal that
isn't level, its channel's tilt in place of the hood angle (`--hood-step` steps the tilt) and both wheels at
`wheel_rps`. Its shot is the pinch model's exit, flown as a rigid piece with its drag and its orientation, and a row
scores only if all of the piece fits through the opening at the crossing (its outline's points, turned as it flies) and
nothing touches an obstacle first. At a goal entered going up, a piece's row must also **peak at least 0.10 m above the
opening's center** (`UPWARD_APEX_MARGIN` in `scrimmage/testrange/aim.py`), so the piece is still rising as it crosses.
Flown in the world, a row that crosses flat at its apex catches the SPEAKER's front lip. The margin costs the
flattest, slowest shots and the farthest distances: the example robot's table stops at 2.37 m with it, 2.57 m without
it. A ball's rows at a goal entered going up take the same margin (`tests/test_aim_upward.py`). Its UNCALIBRATED
line names the piece's stiffness, the tread's friction and the drag coefficient as the estimates, and
says lift isn't modeled. A level goal (the hub) is refused for it. It takes longer than a ball's: about 15 s for 3
SPEAKER distances with 7 tilts, 35 s for 5 with 16, and about a minute for the example's 8 with 21.

Robot code should **hold fire beyond the table's reach** rather than clamp to its last row; the sample does.
