# Demo Visual Asset Renderer (`scripts/demo_capture`)

Renders `1920x1080` PNG slides and an animated terminal replay MP4 for `DEMO_SCRIPT.md` directly from committed results in `results/` with **zero Cloud calls** and **zero network calls**.

## Usage

```bash
pip install -e ".[demo]"
PYTHONPATH=src:. python scripts/demo_capture/render_assets.py
```

## Generated Assets (`results/demo_assets/`)
- `01_problem_hook.png` (`1920x1080`): The problem and arena overview
- `02_four_arms.png` (`1920x1080`): Four-arm comparison diagram
- `03_rotated_replay.png` (`1920x1080`): Final keyframe of the rotated-identifier replay
- `03_rotated_replay.mp4` (`1920x1080`, requires `ffmpeg`): Animated terminal replay of Arm C missing vs Arm A catching a rotated-identifier attacker on sealed seed 101
- `04_sealed_headline.png` (`1920x1080`): Sealed `freeze-v2` headline recall chart, paired 95% CIs, and F6 post-hoc miss stress
- `05_honest_limits.png` (`1920x1080`): Quiet-reuse frozen weights vs equalized `+3.5` weight sensitivity and honest limits
- `06_cloud_and_amp.png` (`1920x1080`): Live Meko Cloud `cloud-v2` parity, usage, client-side latency chart, and real Meko AMP Postgres 30-seed run summary
