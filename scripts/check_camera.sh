#!/usr/bin/env bash
# Verify the fixed camera is back in the pose recorded in camera_reference.json.
# Extra check_camera.py flags pass through, e.g.:
#   ./scripts/check_camera.sh --generate-markers tags.png   # printable tag sheet
#   ./scripts/check_camera.sh --live                        # aim the camera
#   ./scripts/check_camera.sh --save-reference              # pin the current pose
#   ./scripts/check_camera.sh                               # verify; exit 1 if moved
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
exec uv run scripts/check_camera.py \
  --camera "$POSE_CAMERA" \
  --marker-mm "$POSE_MARKER_MM" \
  --tolerance "$POSE_TOLERANCE" \
  "$@"
