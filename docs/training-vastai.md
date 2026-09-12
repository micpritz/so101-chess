# Training on vast.ai

Prerequisites: processed dataset at `DATASET_REPO` on the Hub, a HuggingFace **write** token at hand, a [vast.ai](https://vast.ai) account with credit.

Reference point: fine-tuning SmolVLA (450M) for 20k steps takes ~4 h on a single A100.

## 1. Rent an instance

In the vast.ai console, pick an offer with:

- 1× GPU — A100 80GB for the reference speed, or an RTX 4090 (the 450M model fits; halve `BATCH_SIZE` in `config.env` if it OOMs)
- a recent PyTorch or Ubuntu 24.04 template with **CUDA ≥ 12**
- ≥ 60 GB disk
- on-demand (not interruptible) for a first run

## 2. Connect

Copy the SSH command from the vast console ("Connect") and `ssh` in.

## 3. Set up the box

```bash
apt-get update && apt-get install -y git ffmpeg tmux
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env
git clone https://github.com/micpritz/so101-chess.git && cd so101-chess
uv sync --frozen --no-default-groups --group train
uv run hf auth login    # paste the write token
uv run wandb login      # optional; then train with --wandb.enable=true
```

`--frozen` installs exactly the committed `uv.lock` — the same versions validated locally. No robot/hardware deps are installed on the box.

## 4. Train

Run inside tmux so a dropped SSH connection doesn't kill the run:

```bash
tmux new -s train
./scripts/train.sh
```

(Detach: `Ctrl-b d`, reattach: `tmux attach -t train`.) Watch the loss going down and checkpoints being written to `outputs/train/`. The fine-tuned model is pushed to `POLICY_REPO` on the Hub when training completes.

## 5. Verify, salvage, destroy

1. Confirm `https://huggingface.co/<POLICY_REPO>` exists and contains the final weights.
2. If the push failed, copy the last checkpoint off the box before proceeding: `scp -r <ssh-host>:so101-chess/outputs/train ./`
3. **Destroy the instance** in the vast console. Stopping is not destroying — a stopped instance keeps billing for storage.

## Other policies

Same runbook. Change `POLICY`/`POLICY_REPO` in `config.env` (and add the policy's extra to `pyproject.toml` — see README "Using another VLA") before pushing the branch you clone here.
