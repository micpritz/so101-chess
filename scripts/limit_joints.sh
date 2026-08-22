#!/usr/bin/env bash
# Shave $JOINT_MARGINS_DEG off both ends of a joint's range and burn the result into
# the servos, so the motor itself refuses to drive into its mechanical hard stop.
# Run once after every `lerobot-calibrate` — calibrating restores the full range.
# Extra flags pass through, e.g.: ./scripts/limit_joints.sh --check
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
exec uv run scripts/limit_joints.py \
  --port="$ROBOT_PORT" \
  --id="$ROBOT_ID" \
  --margins="$JOINT_MARGINS_DEG" \
  "$@"
