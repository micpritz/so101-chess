#!/usr/bin/env bash
# Interactively prompt the policy on the real arm: type a task, watch it run, type another.
# Extra lerobot-rollout flags pass through, e.g.: ./scripts/prompt.sh --duration=0
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
exec uv run scripts/prompt.py \
  --robot.type=so101_follower \
  --robot.port="$ROBOT_PORT" \
  --robot.id="$ROBOT_ID" \
  --robot.cameras="$CAMERAS" \
  --robot.max_relative_target="$MAX_RELATIVE_TARGET" \
  --task="$TASK" \
  --policy.path="$POLICY_PATH" \
  --policy.device=mps \
  --rename_map="$RENAME_MAP" \
  --fps="$INFER_FPS" \
  --duration="$PROMPT_SECONDS" \
  "$@"
