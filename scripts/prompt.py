#!/usr/bin/env python
"""Interactive prompting for a VLA policy on the real arm.

Loads the policy and connects the hardware once, then reads task strings from
stdin and runs each one on the arm.  Re-prompting costs nothing: only the task
string changes between runs, so you skip the ~10 s policy load that a fresh
`lerobot-rollout` pays every time.

Everything except the REPL is LeRobot's: the flags are `lerobot-rollout`'s
`RolloutConfig`, the hardware/policy wiring is `build_rollout_context`, and the
control loop reuses `BaseStrategy`'s helpers.

    ./scripts/prompt.sh                     # uses config.env
    ./scripts/prompt.sh --duration=0        # each prompt runs until Ctrl-C
"""

import logging
import time
from threading import Event

from lerobot.cameras.opencv import OpenCVCameraConfig  # noqa: F401  (registers --robot.cameras types)
from lerobot.cameras.realsense import RealSenseCameraConfig  # noqa: F401
from lerobot.configs import parser
from lerobot.robots import so_follower  # noqa: F401  (registers so100_/so101_follower --robot.type)
from lerobot.teleoperators import so_leader  # noqa: F401  (registers --teleop.type)
from lerobot.rollout import RolloutConfig, build_rollout_context
from lerobot.rollout.strategies.base import BaseStrategy
from lerobot.rollout.strategies.core import send_next_action
from lerobot.utils.robot_utils import precise_sleep
from lerobot.utils.utils import init_logging

logger = logging.getLogger(__name__)

BANNER = """
Type a task and press Enter to run it on the arm.  Commands:
  :secs N   seconds per prompt (0 = run until Ctrl-C)
  :home     interpolate back to the pose captured at startup
  :task     show the current task
  :quit     exit (Ctrl-D also works)
Ctrl-C during a run stops that run and returns you here.
"""


class PromptStrategy(BaseStrategy):
    """`BaseStrategy` with a REPL in front of the control loop."""

    def run(self, ctx) -> None:
        cfg = ctx.runtime.cfg
        self.seconds = cfg.duration  # 0 == until interrupted
        print(BANNER)
        if cfg.task:
            print(f"config.env task: {cfg.task!r}")

        while True:
            try:
                line = input("\ntask> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if not line:
                continue
            if line.startswith(":"):
                if self._command(line, ctx):
                    return
                continue
            self._set_task(ctx, line)
            self._drive(ctx)

    def _command(self, line: str, ctx) -> bool:
        """Handle a `:command`.  Returns True when the REPL should exit."""
        cmd, _, arg = line[1:].partition(" ")
        if cmd in ("quit", "q", "exit"):
            return True
        if cmd == "secs":
            try:
                self.seconds = max(0.0, float(arg))
            except ValueError:
                print(f"  not a number: {arg!r}")
                return False
            how_long = f"{self.seconds:g}s" if self.seconds else "until Ctrl-C"
            print(f"  each prompt now runs {how_long}")
        elif cmd == "home":
            print("  returning to the startup pose ...")
            self._return_to_initial_position(ctx.hardware)
        elif cmd == "task":
            print(f"  {ctx.runtime.cfg.task!r}")
        else:
            print(BANNER)
        return False

    def _set_task(self, ctx, task: str) -> None:
        """Point the policy at a new instruction.

        Both inference engines read `_task` fresh on every inference, so the
        assignment is enough; the reset drops actions still queued from the
        previous prompt (SmolVLA buffers `n_action_steps` of them) so the new
        instruction takes effect on the next tick rather than ~50 ticks later.
        """
        ctx.runtime.cfg.task = task
        self._engine._task = task
        self._engine.reset()

    def _drive(self, ctx) -> None:
        """`BaseStrategy.run`'s loop, bounded by `self.seconds` and interruptible."""
        cfg = ctx.runtime.cfg
        robot = ctx.hardware.robot_wrapper
        interpolator = self._interpolator
        control_interval = interpolator.get_control_interval(cfg.fps)

        how_long = f"{self.seconds:g}s" if self.seconds else "until Ctrl-C"
        print(f"  running ({how_long}) ...")

        ticks = slow = 0
        start = time.perf_counter()
        self._engine.resume()
        try:
            while not ctx.runtime.shutdown_event.is_set():
                if self.seconds and (time.perf_counter() - start) >= self.seconds:
                    break
                loop_start = time.perf_counter()

                obs = robot.get_observation()
                obs_processed = self._process_observation_and_notify(ctx.processors, obs)
                if self._handle_warmup(cfg.use_torch_compile, loop_start, control_interval):
                    continue

                action = send_next_action(obs_processed, obs, ctx, interpolator)
                self._log_telemetry(obs_processed, action, ctx.runtime)
                ticks += 1

                dt = time.perf_counter() - loop_start
                if (sleep_t := control_interval - dt) > 0:
                    precise_sleep(sleep_t)
                else:
                    slow += 1
        except KeyboardInterrupt:
            print("\n  stopped")
        finally:
            self._engine.pause()

        elapsed = time.perf_counter() - start
        rate = ticks / elapsed if elapsed else 0.0
        note = f", {slow} tick(s) over budget" if slow else ""
        print(f"  {ticks} ticks in {elapsed:.1f}s ({rate:.1f} Hz, target {cfg.fps:g}){note}")


@parser.wrap()
def prompt(cfg: RolloutConfig) -> None:
    init_logging()
    # A plain Event (rather than ProcessSignalHandler) leaves SIGINT raising
    # KeyboardInterrupt, so Ctrl-C aborts the current run instead of the process.
    ctx = build_rollout_context(cfg, Event())
    strategy = PromptStrategy(cfg.strategy)
    try:
        strategy.setup(ctx)
        strategy.run(ctx)
    finally:
        strategy.teardown(ctx)


if __name__ == "__main__":
    prompt()
