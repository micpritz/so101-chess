# CLAUDE.md

Template repo for SO-101 + VLA pipelines (record → HF Hub → train on vast.ai → infer locally). Chess is only the example task — **no task-specific code belongs here**; the task is a language string in `config.env`.

## The lean rule

- Prefer documented LeRobot CLI invocations over new code.
- `scripts/*.sh` must stay logic-free passthroughs: `source config.env` + one `exec uv run lerobot-*` + `"$@"`.
- No abstraction layers until a second concrete consumer exists. Policies are already abstracted by `--policy.path`; "support another VLA" means changing `POLICY` in `config.env`, not adding code.
- First-party Python is limited to what LeRobot has no CLI for: `scripts/process_dataset.py` (post-processing logic goes in its `transform()`/`transform_features()`, nothing else), `scripts/limit_joints.py` (writes joint safety margins into the servo EEPROM), and `scripts/check_camera.py` (measures camera-pose drift against printed ArUco tags). Do not add a fourth without the same justification.
- Joint safety limits live in the servos, not in code: `scripts/limit_joints.sh` shaves `JOINT_MARGINS_DEG` off both ends of a calibrated range. Margins must stay symmetric — LeRobot's zero is `(range_min + range_max) / 2`, so an asymmetric margin silently shifts every recorded degree. See `docs/joint-limits.md`.
- Camera pose is verified against the scene, not assumed: `scripts/check_camera.sh` measures drift from a saved reference in board-plane mm/degrees. Task-agnostic — the tags define the frame, so nothing about it knows what is being manipulated. See `docs/camera-pose.md`.

## Commands

- Local (Mac): `uv sync` — installs the default `robot` group.
- Training box (CUDA): `uv sync --frozen --no-default-groups --group train`.
- Pipeline: `scripts/check_camera.sh` → `scripts/teleop.sh` → `scripts/record.sh` → `uv run scripts/process_dataset.py` → `scripts/train.sh` (on the GPU box) → `scripts/rollout.sh`.

## Conventions

- Everything user/machine-specific lives in `config.env`. **Never** put tokens or secrets there — auth comes from `hf auth login` / `wandb login`.
- Raw datasets (`DATASET_REPO_RAW`) are immutable; processing writes to `DATASET_REPO`.
- No `src/`, no tests, no CI — deliberate; the runbooks in `docs/` (one per pipeline phase) are the verification path, since real tests need the arm.
- Dependency changes: edit `pyproject.toml`, run `uv lock`, commit `uv.lock`.
