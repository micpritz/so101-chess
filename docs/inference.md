# Running the policy on the arm

Prerequisites: fine-tuned model at `POLICY_REPO` on the Hub, arm calibrated, `config.env` filled in.

**Safety**: clear the workspace of anything that shouldn't be grabbed, keep people's hands out of reach, and keep the power supply within reach — unplugging is the e-stop.

```bash
./scripts/rollout.sh
```

This loads `POLICY_REPO`, runs inference locally (`--policy.device=mps` on Apple Silicon), and executes `TASK` on the arm.

Notes:

- The task string should match the phrasing used when recording the dataset — the policy was conditioned on it.
- Cameras must deliver frames that look like the training data. If your `transform()` in `scripts/process_dataset.py` changes what the camera sees (crop/resize), reproduce the effect at inference time — preferably by setting the camera `width`/`height` in `CAMERAS` to match, since `lerobot-rollout` consumes raw camera frames.
- Jerky motion / the Mac can't keep the control frequency? Use real-time-chunking inference:

  ```bash
  ./scripts/rollout.sh --inference.type=rtc --inference.rtc.execution_horizon=10
  ```

- To teleoperate between evaluation episodes (e.g. to reset the scene), pass leader-arm flags through: `./scripts/rollout.sh --teleop.type=so101_leader --teleop.port=$TELEOP_PORT --teleop.id=$TELEOP_ID`.
