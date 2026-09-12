# Recording a dataset

Prerequisites: arms calibrated (see README), `config.env` filled in, `uv run hf auth login` done.

## 1. Camera pose check

```bash
./scripts/check_camera.sh
```

Confirms the camera is where it was for the previous sessions, so episodes recorded weeks apart agree about where the board is. Exits non-zero if it has drifted — re-aim it before recording rather than after. First time through, set the reference instead: see [docs/camera-pose.md](camera-pose.md).

## 2. Teleop sanity check

```bash
./scripts/teleop.sh
```

The leader arm drives the follower and the camera streams are displayed. Check the framing — board and pieces fully visible, nothing blocking the wrist camera — and that motion tracks smoothly. `Ctrl-C` to stop.

## 3. Record

```bash
./scripts/record.sh
```

Records `NUM_EPISODES` episodes of `TASK` and pushes the raw dataset to `DATASET_REPO_RAW` on the Hub.

Keyboard controls during recording: **→** end the current episode/reset early, **←** re-record the current episode, **Esc** stop the session.

Tips for usable data:

- ~50 episodes is the SmolVLA-recommended minimum; 25 was shown to be too few.
- Repeat each variation several times — the SmolVLA reference dataset used 50 episodes across 5 object positions, 10 each.
- End episodes cleanly: gripper released, arm clear of the piece.
- Keep lighting consistent; avoid casting shadows over the board while teleoperating.
- Botched a demo? Re-record it immediately (**←**).

Session interrupted or want more episodes later:

```bash
./scripts/record.sh --resume=true
```

## 4. Verify on the Hub

The dataset appears at `https://huggingface.co/datasets/<DATASET_REPO_RAW>`. Spot-check episodes in the [dataset visualizer](https://huggingface.co/spaces/lerobot/visualize_dataset), or replay one on the arm:

```bash
uv run lerobot-replay --robot.type=so101_follower --robot.port=$ROBOT_PORT --robot.id=$ROBOT_ID --dataset.repo_id=$DATASET_REPO_RAW --dataset.episode=0
```

## 5. Post-process

Training consumes a processed copy (`DATASET_REPO`); the raw dataset is never modified, so processing stays re-runnable as its code evolves.

```bash
uv run scripts/process_dataset.py
```

This downloads `DATASET_REPO_RAW`, applies `transform()` from [scripts/process_dataset.py](../scripts/process_dataset.py) to every frame (identity until you edit it), and pushes `DATASET_REPO`. After changing the transform, re-run with `--force`; to build locally without uploading, add `--no-push`.

Not every edit needs custom code: `lerobot-edit-dataset` handles deleting/splitting/merging episodes, and `lerobot-train` has train-time image augmentation (`--dataset.image_transforms.enable=true`) if you want augmentation rather than baked-in changes.
