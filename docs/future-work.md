# Future work

Things Scrimmage doesn't simulate yet that would be worth adding. None of them is built. Rough edges found while writing
the getting-started guides are in [usability-future-work.md](usability-future-work.md).

## CAN bus contention

Every CAN device answers at once, however many share a bus. Simulating bus load (how full each bus is) and latency
(how late commands and readings arrive) would show a team what moving devices to another bus buys them.

## CAN bus faults

A CAN bus can't come unplugged or fail in Scrimmage. A fault injected mid-match (a whole bus, or everything past a break
in it, going quiet) would let a team try how its robot code notices and copes. Scrimmage has no fault injection of any
kind today.

## Electrical faults

- A breaker tripping, so a motor or a module loses power partway through a match.
- A loose power wire, cutting power on and off.
- Brownout enforced. Today it is reported, not enforced: the robot code sees the battery voltage, but outputs aren't
  disabled below 6.8 V as a real controller would (see the README's
  [Limits of this prototype](../README.md#limits-of-this-prototype)).

## LaserCAN on several CAN buses

A LaserCAN's ID takes no bus: Grapple has no WPILib 2027 release yet. When it does, `LaserCAN:<id>@<bus>` should work
like the other CAN devices.

## Pneumatics hubs on several CAN buses

A PCM or Pneumatic Hub is told apart by its module number only. WPILib 2027 takes a bus when the robot code makes one,
but its simulation data is keyed by module number, so the same number on two buses collides in WPILib itself. This needs
WPILib's simulation to key hubs by bus first.
