#!/usr/bin/env python
"""Keep SO-101 joints off their mechanical hard stops.

`lerobot-calibrate` records a joint's range by sweeping it stop to stop, then
writes those raw ticks straight into the servo's `Min/Max_Position_Limit`
registers.  The firmware limits therefore land *exactly on* the hard stops: a
policy or a leader arm that commands the end of the range drives the joint into
its stop and the motor stalls there.  On the elbow, holding the arm's weight,
that is what burns it out.

This shaves a margin off both ends of a joint's range and writes it back to the
servo's EEPROM, so the limit is enforced by the motor itself -- not by Python,
and not only while a LeRobot script happens to be running.

The margin is applied *symmetrically*, which matters more than it looks.
LeRobot derives a joint's zero from `mid = (range_min + range_max) / 2`, so
taking the same amount off each end leaves `mid` -- and therefore every recorded
degree, every dataset and every trained policy -- bit-for-bit unchanged.

    ./scripts/limit_joints.sh --check     # print what would change, write nothing
    ./scripts/limit_joints.sh             # apply

Re-run it after every `lerobot-calibrate`: calibrating restores the full range.
"""

import argparse
import json
from pathlib import Path

from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig

RESOLUTION = 4095  # STS3215 encoder counts per turn, minus one
DEG_PER_TICK = 360 / RESOLUTION

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("--port", required=True)
p.add_argument("--id", required=True)
p.add_argument("--margins", required=True, help='degrees off each end, e.g. \'{"elbow_flex": 10}\'')
p.add_argument("--check", action="store_true", help="report only; write nothing")
p.add_argument("--restore", action="store_true", help="put the full range back (undo the margins)")
p.add_argument("--offline", action="store_true", help="skip the motor bus; inspect the file only")
p.add_argument("--calibration-dir", type=Path, default=None, help="override LeRobot's calibration dir")
args = p.parse_args()

margins = json.loads(args.margins)
robot = SO101Follower(SO101FollowerConfig(port=args.port, id=args.id, calibration_dir=args.calibration_dir))
if not robot.calibration:
    raise SystemExit(f"no calibration at {robot.calibration_fpath} -- run lerobot-calibrate first")
unknown = set(margins) - set(robot.bus.motors)
if unknown:
    raise SystemExit(f"unknown joint(s) {sorted(unknown)}; expected one of {list(robot.bus.motors)}")

# The full-range values this script derives its margins from.  Without this, a
# second run would shave a margin off an already-shaved range and creep inward.
sidecar = robot.calibration_fpath.with_name(f"{args.id}.full-range.json")
current = {j: [c.range_min, c.range_max] for j, c in robot.calibration.items()}
source, origin = current, "calibration file (full range)"
if sidecar.is_file():
    saved = json.loads(sidecar.read_text())
    if saved.get("limited") == current:
        source, origin = saved["full_range"], f"{sidecar.name} (this script's own previous output)"
    else:
        origin = "calibration file -- recalibrated since the last run, re-reading full range"

plan = {}
for joint, (lo, hi) in source.items():
    ticks = 0 if args.restore else round(margins.get(joint, 0) / DEG_PER_TICK)
    plan[joint] = [lo + ticks, hi - ticks]
    if plan[joint][0] >= plan[joint][1]:
        raise SystemExit(f"margin for '{joint}' exceeds its range")

print(f"robot   {args.id} on {args.port}")
print(f"source  {origin}\n")
head = f"{'joint':<14} {'full range':>13} {'->':^4} {'limited':>13}   {'reachable':>19}  {'zero (mid)':>14}"
print(head + "\n" + "-" * len(head))
for joint, (lo, hi) in source.items():
    nlo, nhi = plan[joint]
    mid, was = (nlo + nhi) / 2, (lo + hi) / 2
    span = f"{(nlo - mid) * DEG_PER_TICK:+7.1f}..{(nhi - mid) * DEG_PER_TICK:+7.1f} deg"
    zero = f"{was:g} -> {mid:g}" if mid != was else f"{mid:g} unchanged"
    mark = "  <-- margin" if margins.get(joint) else ""
    print(f"{joint:<14} {f'{lo}..{hi}':>13} {'->':^4} {f'{nlo}..{nhi}':>13}   {span:>19}  {zero:>14}{mark}")

if args.offline:
    # Restoring only ever widens a window, so it is safe to write the file with no
    # motors present.  LeRobot notices the file no longer matches the servos and
    # writes it back to them on the next connect.
    if args.restore:
        for joint, (lo, hi) in plan.items():
            robot.calibration[joint].range_min, robot.calibration[joint].range_max = lo, hi
        robot._save_calibration()
        sidecar.unlink(missing_ok=True)
        print(f"\nfull range restored in {robot.calibration_fpath} (motors not contacted).")
        print("LeRobot will write it to the servos on the next connect.")
    raise SystemExit(0)

bus = robot.bus
bus.connect()
try:
    on_motors = bus.read_calibration()
    drift = [
        j for j, c in robot.calibration.items()
        if (on_motors[j].range_min, on_motors[j].range_max, on_motors[j].homing_offset)
        != (c.range_min, c.range_max, c.homing_offset)
    ]
    if drift:
        print(f"\nnote: servo EEPROM disagrees with the calibration file for {drift}")
        for j in drift:
            on, fl = on_motors[j], robot.calibration[j]
            print(f"   {j:<14} motor {on.range_min}..{on.range_max} ho={on.homing_offset}"
                  f"   file {fl.range_min}..{fl.range_max} ho={fl.homing_offset}")

    # Narrowing a joint's window while it is physically parked OUTSIDE that window
    # leaves it stuck: the servo will not drive back in, and holding against a goal
    # it cannot reach is exactly the stall this script exists to prevent.  Check
    # first, in the frame that will apply *after* any homing-offset change.
    here = bus.sync_read("Present_Position", num_retry=2, normalize=False)
    guard = round(2 / DEG_PER_TICK)
    stuck = []
    for joint, (lo, hi) in plan.items():
        shift = robot.calibration[joint].homing_offset - on_motors[joint].homing_offset
        after = here[joint] - shift
        if not (lo + guard) <= after <= (hi - guard):
            stuck.append((joint, here[joint], after, lo, hi))
    if stuck:
        print("\n!! joint(s) are parked outside the window they would be given:")
        for joint, now, after, lo, hi in stuck:
            print(f"   {joint:<14} now {now} ticks -> {after} after the write; "
                  f"allowed {lo}..{hi}")
        print("\n   Writing this would leave them unable to move: the servo will not")
        print("   drive back into a window it is already outside of.")
        print("   Let the arm go limp, move the joint by hand to mid-range, then re-run.")
        if not args.check:
            raise SystemExit(1)

    if args.check:
        print("\n--check: nothing written.")
        raise SystemExit(0)

    bus.disable_torque()  # never rewrite Homing_Offset on a powered joint
    for joint, (lo, hi) in plan.items():
        robot.calibration[joint].range_min, robot.calibration[joint].range_max = lo, hi
    bus.write_calibration(robot.calibration)

    back = bus.read_calibration()
    bad = [j for j, (lo, hi) in plan.items() if (back[j].range_min, back[j].range_max) != (lo, hi)]
    if bad:
        raise SystemExit(f"verification failed -- motors did not accept limits for {bad}")
    print("\nwritten to the servos and verified by read-back.")
finally:
    bus.disconnect()

robot._save_calibration()
if args.restore:
    sidecar.unlink(missing_ok=True)
else:
    sidecar.write_text(json.dumps(
        {"full_range": source, "limited": plan, "margins_deg": margins}, indent=4) + "\n")
print(f"calibration  {robot.calibration_fpath}")
print(f"full range   {sidecar}   (keep this -- it is how re-runs stay idempotent)")
