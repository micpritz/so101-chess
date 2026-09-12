#!/usr/bin/env python
"""Post-process a recorded dataset: download raw from the HF Hub, apply transform()
to every frame, push the processed result to a new Hub repo.

The raw dataset ($DATASET_REPO_RAW) is never modified — processing is always
re-runnable from the immutable raw data.

Edit transform() below (and transform_features() if shapes change) to implement
your post-processing. As shipped, both are identity pass-throughs, so the output
is a 1:1 copy of the raw dataset.

NOTE: if your transform changes what the cameras see (crop, resize, ...), the
policy learns on transformed frames — apply the same transform to camera frames
at inference time.

Usage:
    uv run scripts/process_dataset.py [--force] [--no-push]

Repos default to DATASET_REPO_RAW / DATASET_REPO from config.env; override with
--raw-repo / --out-repo. --force deletes a previous local output build first.
--no-push builds locally without uploading (smoke testing).
"""

import argparse
import shutil
from copy import deepcopy
from pathlib import Path

import numpy as np
import torch

from lerobot.datasets.lerobot_dataset import LeRobotDataset
from lerobot.utils.constants import DEFAULT_FEATURES, HF_LEROBOT_HOME

REPO_ROOT = Path(__file__).resolve().parent.parent


# ─── Edit these two functions ────────────────────────────────────────────────


def transform(frame: dict) -> dict:
    """Edit a single frame. Called once per frame, in order.

    `frame` maps feature names to values: camera features are HWC uint8 numpy
    arrays, state/action are float32 numpy arrays, "task" is the language
    instruction string. Return the (modified) frame; its keys/shapes must match
    what transform_features() declares.

    Example — resize the "top" camera to 240x320:
        import cv2
        frame["observation.images.top"] = cv2.resize(
            frame["observation.images.top"], (320, 240)  # cv2 takes (width, height)
        )
    """
    return frame


def transform_features(features: dict) -> dict:
    """Adjust feature specs when transform() changes shapes/keys.

    Example — matching the resize above (camera shapes are (height, width, channels)):
        features["observation.images.top"]["shape"] = (240, 320, 3)
    """
    return features


# ─── Pipeline (no need to edit below) ────────────────────────────────────────


def load_config_env() -> dict[str, str]:
    """Minimal parser for config.env (KEY=VALUE lines, ${VAR} interpolation)."""
    env: dict[str, str] = {}
    for line in (REPO_ROOT / "config.env").read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip("'\"")
        for name, val in env.items():
            value = value.replace("${" + name + "}", val)
        env[key.strip()] = value
    return env


def to_hwc_uint8(value: torch.Tensor | np.ndarray, hwc_shape: tuple) -> np.ndarray:
    """Normalize a decoded camera frame to HWC uint8 for transform()/the writer."""
    if isinstance(value, torch.Tensor):
        value = value.numpy()
    h, w, c = hwc_shape
    if value.shape == (c, h, w):
        value = np.transpose(value, (1, 2, 0))
    if value.dtype != np.uint8:
        value = (np.clip(value, 0.0, 1.0) * 255).round().astype(np.uint8)
    return value


def main() -> None:
    config = load_config_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-repo", default=config.get("DATASET_REPO_RAW"))
    parser.add_argument("--out-repo", default=config.get("DATASET_REPO"))
    parser.add_argument("--force", action="store_true", help="delete an existing local output build first")
    parser.add_argument("--no-push", action="store_true", help="build locally, skip the Hub upload")
    args = parser.parse_args()
    if not args.raw_repo or not args.out_repo:
        parser.error("set DATASET_REPO_RAW and DATASET_REPO in config.env, or pass --raw-repo/--out-repo")

    src = LeRobotDataset(args.raw_repo, return_uint8=True)
    src_user_keys = [k for k in src.meta.features if k not in DEFAULT_FEATURES]
    camera_keys = set(src.meta.camera_keys)
    features = transform_features(
        {k: deepcopy(src.meta.features[k]) for k in src_user_keys}
    )

    out_root = HF_LEROBOT_HOME / args.out_repo
    if out_root.exists():
        if not args.force:
            raise SystemExit(f"Output already exists: {out_root}\nRe-run with --force to rebuild it.")
        shutil.rmtree(out_root)

    dst = LeRobotDataset.create(
        repo_id=args.out_repo,
        fps=src.meta.fps,
        features=features,
        robot_type=src.meta.robot_type,
        use_videos=len(src.meta.video_keys) > 0,
    )

    print(f"Processing {src.num_frames} frames / {src.num_episodes} episodes from {args.raw_repo}")
    current_episode = None
    for i in range(src.num_frames):
        item = src[i]
        if current_episode is None:
            current_episode = item["episode_index"].item()
        elif item["episode_index"].item() != current_episode:
            dst.save_episode()
            print(f"  saved episode {current_episode}")
            current_episode = item["episode_index"].item()

        frame = {}
        for key in src_user_keys:
            value = item[key]
            if key in camera_keys:
                value = to_hwc_uint8(value, src.meta.features[key]["shape"])
            elif isinstance(value, torch.Tensor):
                value = value.numpy()
            frame[key] = value
        frame["task"] = item["task"]
        dst.add_frame(transform(frame))

    if current_episode is not None:
        dst.save_episode()
        print(f"  saved episode {current_episode}")
    dst.finalize()

    if args.no_push:
        print(f"Done (not pushed). Local build: {out_root}")
    else:
        dst.push_to_hub()
        print(f"Done. Pushed to https://huggingface.co/datasets/{args.out_repo}")


if __name__ == "__main__":
    main()
