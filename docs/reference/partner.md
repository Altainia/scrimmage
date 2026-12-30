# The partner robot

A robot config's `[partner]` table puts a second robot on the field with no robot program: a stock chassis on a 6-wheel
tank drive that just sits there, for your robot to push, lift or get stuck on. It collides with your robot, the field
and game pieces. Your robot must be built from `[[part]]` entries.

**In the app:** the Test tab's Setup has **Partner robot**, which puts one ahead of your robot without editing the
robot file: see [A partner robot](../guide/test-tab.md#a-partner-robot). This page is the `[partner]` table, for
people who edit the robot file by hand.

```toml
[partner]
start = [4.27, 0.035, 180.0]     # x (m), y (m), heading (deg), field coordinates like [robot] start_pose
brake = true
```

| key | unit | default | meaning |
|---|---|---|---|
| `start` | m, m, deg | `start` or `hang` | where its center starts and which way it faces, like `[robot] start_pose` ([field coordinates](robot-config.md#field-coordinates)) |
| `hang` | | `start` or `hang` | `{ hold = "<chain>", along = <m>, across = <m> }`: it hangs from that chain of the range instead ([below](#a-partner-hanging-on-a-chain)) |
| `length`, `width` | m | 0.7, 0.7 | its frame without bumpers, at least 0.4 m each (its wheels fit inside) |
| `mass` | kg | 60 | the whole partner, bumpers and battery included (an estimate of a full robot). It must be more than its drive's 2.5 kg |
| `bumper_clearance` | m | 0.02 | its bumpers' bottom above the carpet |
| `brake` | | `true` | `true`: its drive is in brake mode; `false`: its wheels coast |

**Brake mode is not a lock.** A braked drive resists being pushed through its motors' back-EMF, and so does the
partner: two CIMs a side through 10.71 to 1 give each wheel 0.29 N·m·s/rad of damping (an estimate, from the motor
model the robot's own motors use). A shoved braked partner still rolls, only slower.

**Where it may start.** A partner whose outline (frame plus bumpers) overlaps the robot's start or a field element on
the carpet is an error: `[partner] starts inside the robot (their outlines overlap by 0.20 m)`. No part of the robot can
be named `partner`.

## Its signals

Scenario checks (`at_end`, `always`) can read three signals. They read from where it rested 0.3 s after a reset.

- `partner.height` (in): its frame's lowest corner above where it rested.
- `partner.tilt` (degrees from level).
- `partner.moved` (in): how far its center has gone across the floor.

## A partner hanging on a chain

`hang = { hold = "chain_blue_center", along = 0.45, across = -0.05 }` in place of `start` hangs the partner from a
`kind = "chain"` element ([Chains](../guide/terrain.md#chains)).

- `along` is meters from the chain's low point along its `yaw_deg`, and `across` meters to the side (to the left of
  `yaw_deg`). Both are signed and default to 0.
- It faces along the chain, its length along it. Its top sits 2 cm (a choice) under the chain's joint nearest `along`,
  `across` to the side, held there by a weld that keeps it level: it doesn't swing, and its hook is a weld, not a hook.
- `along` must leave that joint inside the chain: at most half the span less one link (1.14 m on 2024's chains).
  `across` is at most half the partner's width, so the chain stays over its roof.
- The chain doesn't touch a hanging partner.
- It is refused if it starts overlapping your robot's start or anything it would touch, measured in 3D at the start:
  `[partner] starts inside obstacle stage_blue_leg2 (their outlines overlap by 0.15 m)`.
- Its `partner.height` reads from where it would stand on its wheels. It counts for HARMONY
  ([ONSTAGE and HARMONY](../guide/climbing.md#onstage-and-harmony)).

Near the 2024 STAGE this matters: a stock partner under the center chain reaches into the STAGE's core unless it hangs
a little away from it (`across = -0.05` there; the core is on the chain's left). From about 0.65 m from the low point
it overlaps a leg (the legs are FIRST's field CAD's).

Only a chain can take a hanging partner, not a bar, a switch or any other element. On the 2024 range:
`[partner] hang hold 'stage_blue_core' isn't a chain: a hanging partner robot needs a chain; the range's chains:
chain_blue_center, chain_blue_left, chain_blue_right, chain_red_center, chain_red_left, chain_red_right`.
