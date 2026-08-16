#!/usr/bin/env bash
# Fine-tune $POLICY on $DATASET_REPO and push the result to $POLICY_REPO on the HF Hub.
# Runs on any CUDA box — see docs/training-vastai.md for the vast.ai runbook.
# Extra lerobot-train flags pass through, e.g.: ./scripts/train.sh --wandb.enable=true
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
exec uv run lerobot-train \
  --policy.path="$POLICY" \
  --dataset.repo_id="$DATASET_REPO" \
  --batch_size="$BATCH_SIZE" \
  --steps="$STEPS" \
  --output_dir=outputs/train \
  --job_name=so101_vla \
  --policy.device=cuda \
  --policy.push_to_hub=true \
  --policy.repo_id="$POLICY_REPO" \
  "$@"
