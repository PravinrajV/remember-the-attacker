# Demo Visual Asset Renderer (`scripts/demo_capture`)

Renders `1920x1080` PNG slides and an animated terminal replay MP4 for `DEMO_SCRIPT.md` directly from committed results in `results/` with **zero Cloud calls** and **zero network calls**. Every slide passes an automated Matplotlib renderer + PIL `ImageDraw.textbbox` container and frame overflow check (plus a legend-vs-bar-label overlap check).

## Usage

```bash
pip install -e ".[demo]"
PYTHONPATH=src:. python scripts/demo_capture/render_assets.py
```

To regenerate the local seed 101 trace (`results/adaptive_seed101_trace.json`) used by Slide 03 against a running local Meko instance (no Cloud calls):

```bash
MEKO_LOCAL_TOKEN="<your-local-meko-token>" make seed101-trace
```

## Notes on Slide 03 (`results/adaptive_seed101_trace.json`)

- **Local Meko `signal_boost` variance:** On Arm A's frozen cross-play transfer (`round 2, t=3218m`), `signal_boost` is `min(1.4, 0.7 * matched_other)` from local Meko's top-5 `memory_search` results (`score >= 0.22`). Because local Meko's top-5 search is non-deterministic across fresh runs, `matched_other` can vary between runs: `1` other-detector signal hit gives `signal_boost = 0.7` (`composite = 4.9`, `BLOCK`), `2+` hits give `signal_boost = 1.4` (`composite = 5.6`, `BLOCK`), and `0` hits give `signal_boost = 0.0` (`composite = 4.2`, `STEP_UP`). Overall catch rates stayed identical across repeats (`Arm C = 0.25`, `Cross-play A = 0.9167`, `Arm A = 1.0`). Slide 03 is labeled **"one recorded run, seed 101"** and renders directly from `results/adaptive_seed101_trace.json`.
- **Paired event ID renumbering:** `ev_101_00754` (Arm C adaptive) and `ev_101_00755` (Arm A frozen cross-play) are the exact same generated transfer event (`round 2, t=3218m, ip_198_37_80_98, dev_a8132e8c, $1,249.15`), renumbered per run because same-minute tie-breaking in `run_adaptive_world` (`src/rta/eval.py`) depends on `atk_rng` state when tactics are chosen adaptively vs replayed from `frozen_policy`.

## Generated Assets (`results/demo_assets/`)
- `01_problem_hook.png` (`1920x1080`): The problem and arena overview
- `02_four_arms.png` (`1920x1080`): Four-arm comparison diagram
- `03_rotated_replay.png` (`1920x1080`): Final keyframe of the rotated-identifier replay (one recorded run, seed 101)
- `03_rotated_replay.mp4` (`1920x1080`, requires `ffmpeg`): Animated terminal replay of Arm C missing vs Arm A catching a rotated-identifier attacker on sealed seed 101 (one recorded run)
- `04_sealed_headline.png` (`1920x1080`): Sealed `freeze-v2` headline recall chart, paired 95% CIs, and F6 post-hoc miss stress
- `05_honest_limits.png` (`1920x1080`): Quiet-reuse frozen weights vs equalized `+3.5` weight sensitivity and honest limits
- `06_cloud_and_amp.png` (`1920x1080`): Live Meko Cloud `cloud-v2` parity, usage, client-side latency chart, and real Meko AMP Postgres 30-seed run summary
