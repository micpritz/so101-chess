# Keeping joints off their hard stops

`lerobot-calibrate` records a joint's range by sweeping it stop to stop, then writes those raw encoder ticks straight into the servo's `Min_Position_Limit` / `Max_Position_Limit` registers. The firmware limits therefore land **exactly on the mechanical hard stops**.

That is the problem. A policy or a leader arm that commands the end of the range drives the joint into its stop, and the servo keeps pulling against a joint that cannot move. On the elbow, which also carries the arm's weight, that stall is what burns the motor out.

The fix is to shave a margin off both ends of the range and write the result back to the servo, so the limit is enforced by the motor's own firmware — not by Python, and not only while a LeRobot script happens to be running.

## Apply

Order matters. Narrowing a joint's window while it sits *outside* that window leaves it stuck — the servo will not drive back into a range it is already beyond, and holding against a goal it cannot reach is the exact stall this script exists to prevent. The script refuses to write in that case, but save yourself the round trip:

1. **Park the joint mid-range.** Stop any running script; the arm goes limp on disconnect. Support it, and move the elbow to roughly the middle of its travel by hand.
2. **Dry run.** `./scripts/limit_joints.sh --check` — prints the plan, reports any joint parked outside its new window, and writes nothing.
3. **Apply.** `./scripts/limit_joints.sh` — writes to the servos and verifies by read-back.
4. **Verify on the arm.** `./scripts/teleop.sh`, then push the leader elbow to each extreme. The follower should stop short and sit quietly.

If anything looks wrong, put the full range back:

```bash
./scripts/limit_joints.sh --restore             # motors + file
./scripts/limit_joints.sh --restore --offline   # file only, if a motor is unreachable
```

After an `--offline` restore, LeRobot notices the file no longer matches the servos and writes the full range back on the next connect.

The margin comes from `JOINT_MARGINS_DEG` in `config.env`:

```bash
JOINT_MARGINS_DEG='{"elbow_flex": 15, "shoulder_lift": 15}'
```

`elbow_flex` and `shoulder_lift` are the two joints that carry the arm's weight, so they are the ones that stall hard against a stop. `shoulder_pan` is left unrestricted — gravity doesn't load it, and it's what sweeps the arm across the workspace.

**Re-run this after every `lerobot-calibrate`.** Calibrating rewrites the full range and undoes the margin.

## Why the margin is symmetric

LeRobot derives a joint's zero from `mid = (range_min + range_max) / 2`. Take 10° off only one end and `mid` moves by 5° — every degree the arm reports shifts, silently changing what your recorded datasets and trained policies mean.

Taking the **same** margin off both ends leaves `mid` bit-for-bit identical. The reachable window shrinks; the coordinate frame does not. `--check` prints the before/after `mid` so you can see it.

It also protects both stops, which is what you want: stalling into the folded stop damages the motor just as stalling into the extended one does.

## Idempotency

The script keeps a sidecar next to the calibration file:

```
~/.cache/huggingface/lerobot/calibration/robots/so_follower/<ROBOT_ID>.full-range.json
```

It records the pre-margin range, so re-running never shaves a margin off an already-shaved range. Change `JOINT_MARGINS_DEG` and re-run and it recomputes from the full range. Recalibrate and it notices the file no longer matches its own output, and re-reads the fresh full range. `--check` prints which source it used.

## Verifying it took

```bash
./scripts/limit_joints.sh --check
```

Read-back happens automatically on apply — the script fails loudly if a servo did not accept a limit. `--check` also reports any disagreement between the servo EEPROM and the calibration file, which is worth watching: a mismatched `homing_offset` means the arm's whole coordinate frame has drifted from what the file describes.

To confirm on the hardware, run `./scripts/teleop.sh` and push the leader elbow to its extreme. The follower should stop short of its stop and stay there quietly, instead of pushing into it and buzzing.

## One thing to watch while recording

The servo clamps the *goal* it is given; LeRobot does not know it happened, and `send_action` still returns the value it asked for. So if you push the leader past the follower's limited range during `./scripts/record.sh`, the dataset records an action the follower never executed, and the policy learns from a command that does not match the observation.

Keep the leader inside the limited range while recording. The margin is there so the arm never *has* to go further.

## What this does not cover

`MAX_RELATIVE_TARGET` in `config.env` caps how far a single command may move a joint, which limits speed. It does not bound absolute position. The two are complementary: the margin decides where the joint may go, `MAX_RELATIVE_TARGET` decides how fast it may get there.
