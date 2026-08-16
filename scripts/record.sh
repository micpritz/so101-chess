#!/usr/bin/env bash
# Record demonstration episodes; the raw dataset is pushed to $DATASET_REPO_RAW on the HF Hub.
# Extra lerobot-record flags pass through, e.g.:
#   ./scripts/record.sh --resume=true
#   ./scripts/record.sh --dataset.num_episodes=2 --dataset.repo_id=$HF_USER/smoke-test
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
exec uv run lerobot-record \
  --robot.type=so101_follower \
  --robot.port="$ROBOT_PORT" \
  --robot.id="$ROBOT_ID" \
  --robot.cameras="$CAMERAS" \
  --teleop.type=so101_leader \
  --teleop.port="$TELEOP_PORT" \
  --teleop.id="$TELEOP_ID" \
  --dataset.repo_id="$DATASET_REPO_RAW" \
  --dataset.num_episodes="$NUM_EPISODES" \
  --dataset.single_task="$TASK" \
  "$@"
