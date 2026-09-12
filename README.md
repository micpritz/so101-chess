# so101-chess

Template for [SO-101](https://huggingface.co/docs/lerobot/so101) + VLA robot-arm projects, built on [LeRobot](https://huggingface.co/docs/lerobot). The worked example: moving chess pieces with [SmolVLA](https://huggingface.co/docs/lerobot/smolvla). The task is just a language string — chess appears only in example values, so to start your own project: use this repo as a template, edit `config.env`, go.

| Phase | Runs on | Runbook |
|---|---|---|
| 0. Set up & verify the camera rig | your machine | [docs/camera-pose.md](docs/camera-pose.md) |
| 1. Record demos (teleoperation) | your machine | [docs/recording.md](docs/recording.md) |
| 2. Post-process the dataset | your machine | [docs/recording.md](docs/recording.md#5-post-process) |
| 3. Fine-tune the VLA | vast.ai GPU instance | [docs/training-vastai.md](docs/training-vastai.md) |
| 4. Run the policy on the arm | your machine | [docs/inference.md](docs/inference.md) |

Datasets and trained models live on the HuggingFace Hub; nothing large is stored in this repo.

## Setup

Hardware: an SO-101 leader + follower pair ([assembly & calibration guide](https://huggingface.co/docs/lerobot/so101)) and one or more USB cameras.

Software (macOS shown; Linux is the same via `apt`):

```bash
brew install ffmpeg uv
uv sync                  # creates .venv with the full local stack
uv run hf auth login     # HuggingFace write token — needed to push datasets/models
```

**macOS, one extra step after every `uv sync`.** `brew install ffmpeg` now gives you
ffmpeg 9 (`libavutil.61`), but torchcodec only ships loaders for ffmpeg 4–8
(`libavutil.56`–`.60`) and looks for them in `/opt/homebrew/opt/ffmpeg/lib`. All five
fail, torchcodec prints a ~200-line `OSError` traceback, and LeRobot quietly falls back
to the slower pyav decoder. The traceback is alarming and completely benign — but you
can avoid it entirely, because PyAV already bundles the ffmpeg 7 libraries torchcodec
wants:

```bash
mkdir -p .ffmpeg-shim
for l in avutil.59 avcodec.61 avformat.61 avdevice.61 avfilter.10 swscale.8 swresample.5; do
  ln -sf "../$(ls .venv/lib/python3.12/site-packages/av/.dylibs/lib$l.*.dylib | head -1)" ".ffmpeg-shim/lib$l.dylib"
done
```

`config.env` puts that directory on `DYLD_FALLBACK_LIBRARY_PATH`, so torchcodec reuses
the ffmpeg copy PyAV loads anyway instead of pulling in a third one. Skipping this
costs you the traceback and the slower decoder, nothing else; `uv sync` replaces the
`av` package and breaks the symlinks, so re-run it then.

Then fill in `config.env`:

```bash
uv run lerobot-find-port      # serial port of each arm (run once per arm, replug when asked)
uv run lerobot-find-cameras   # camera indices
```

## First-time calibration (once per arm)

```bash
uv run lerobot-calibrate --robot.type=so101_follower --robot.port=$ROBOT_PORT --robot.id=so101_follower
uv run lerobot-calibrate --teleop.type=so101_leader --teleop.port=$TELEOP_PORT --teleop.id=so101_leader
```

Calibration is stored per `--*.id`, so this is one-time unless you reassemble or rename an arm.

Then pull the joints off their hard stops — calibration leaves the servo position limits sitting exactly on them, and stalling into a stop is what kills the elbow motor:

```bash
./scripts/limit_joints.sh
```

Re-run that after any recalibration. See [docs/joint-limits.md](docs/joint-limits.md).

## Camera rig (once, then a check per session)

A fixed camera that drifts between sessions poisons the dataset — the policy learns pixel positions, so a bumped tripod makes day three disagree with day one about where the board is. Print four ArUco tags, stick them on the work surface, and pin the pose:

```bash
./scripts/check_camera.sh --generate-markers tags.png  # print at 100% scale, stick them down
./scripts/check_camera.sh --live                       # aim the camera
./scripts/check_camera.sh --save-reference             # pin this pose as the reference
```

Then verify before each session — it exits non-zero when the camera has moved, so it chains: `./scripts/check_camera.sh && ./scripts/record.sh`. See [docs/camera-pose.md](docs/camera-pose.md).

## Layout

- `config.env` — every per-fork setting (ports, cameras, task, Hub repos, train knobs). No secrets — auth via `hf auth login` / `wandb login`.
- `scripts/` — thin, logic-free wrappers over LeRobot CLIs, plus the dataset post-processing and camera-pose scripts. Extra CLI flags pass through (e.g. `./scripts/record.sh --resume=true`).
- `docs/` — one runbook per pipeline phase, plus [joint-limits.md](docs/joint-limits.md) for the hardware safety margin and [camera-pose.md](docs/camera-pose.md) for camera repeatability.

## Using another VLA

`lerobot-train` and `lerobot-rollout` already abstract the policy behind `--policy.path`. To fine-tune a different one (e.g. pi0):

1. Set `POLICY` in `config.env` (e.g. `lerobot/pi0`) and pick a new `POLICY_REPO`.
2. Add its extra to `pyproject.toml`'s base dependencies (e.g. `lerobot[smolvla,pi]`) and run `uv lock && uv sync`.

Everything else — recording, processing, the vast.ai runbook, rollout — is unchanged.
