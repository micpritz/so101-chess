#!/usr/bin/env bash
# Teleoperation sanity check: the leader arm drives the follower, camera streams displayed.
# Run this before every recording session. Extra lerobot-teleoperate flags pass through.
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
exec uv run lerobot-teleoperate \
  --robot.type=so101_follower \
  --robot.port="$ROBOT_PORT" \
  --robot.id="$ROBOT_ID" \
  --robot.cameras="$CAMERAS" \
  --teleop.type=so101_leader \
  --teleop.port="$TELEOP_PORT" \
  --teleop.id="$TELEOP_ID" \
  --display_data=true \
  "$@"
