#!/usr/bin/env bash
# Run the fine-tuned policy on the real arm, locally (Apple Silicon → MPS).
# Extra lerobot-rollout flags pass through — see docs/inference.md for RTC flags on slow hardware.
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
exec uv run lerobot-rollout \
  --strategy.type=base \
  --robot.type=so101_follower \
  --robot.port="$ROBOT_PORT" \
  --robot.id="$ROBOT_ID" \
  --robot.cameras="$CAMERAS" \
  --task="$TASK" \
  --policy.path="$POLICY_REPO" \
  --policy.device=mps \
  "$@"
