# Demo Script: Remember the Attacker (4:36)

Recorded runtime: **4:36** (under the 5:00 ContextCon video limit). The voiceover text below is the exact final spoken narration split into sections `s1` through `s6`. Every spoken number is traced to a committed file in the repo. All visuals are rendered at `1920x1080` from committed results with zero Cloud calls via `scripts/demo_capture/render_assets.py`.

## Shot List & Timing Order

| Segment | Time | Duration | Visual |
|---|---|---|---|
| Title card | 0:00 to 0:05 | 5 s | Title card ("Remember the Attacker | YugabyteDB ContextCon Challenge 03") |
| `s1` | 0:05 to 0:42 | 37 s | `results/demo_assets/01_problem_hook.png` |
| `s2` | 0:42 to 1:29 | 47 s | `results/demo_assets/02_four_arms.png` |
| `s3` | 1:29 to 2:19 | 50 s | `results/demo_assets/03_rotated_replay.mp4` (keyframe `03_rotated_replay.png`) |
| `s4` | 2:19 to 3:05 | 46 s | `results/demo_assets/04_sealed_headline.png` |
| `s5` | 3:05 to 3:50 | 45 s | `results/demo_assets/05_honest_limits.png` |
| `s6` | 3:50 to 4:31 | 41 s | `results/demo_assets/06_cloud_and_amp.png` |
| Closing card | 4:31 to 4:36 | 5 s | Closing card (`make test`, `make demo`, repo link) |

---

## Title Card (0:00 to 0:05 | 5 s)
- **Visual:** Title card (`1920x1080`)
- **Voiceover:** (silent / music intro)

---

## s1 | 0:05 to 0:42 | The Problem
- **Visual:** `results/demo_assets/01_problem_hook.png` (`1920x1080`)
- **Spoken numbers traced:**
  - `near zero` false alarms -> `0.00` benign step-ups per 100 benign accounts across all 4 arms (`results/sealed_summary.md` Section 1)
- **Voiceover:**
  "Most fraud demos replay a static list of bad IPs. Real account takeover rings don't sit still. The moment a bank blocks an IP, a device, or a mule payee, the attacker spins up fresh identifiers and comes right back, or switches to a new playbook like MFA prompt fatigue. I built Remember the Attacker to test whether shared behavioral memory in Meko keeps catching takeovers after the attacker rotates every identifier or changes tactics, while keeping false alarms near zero."

---

## s2 | 0:42 to 1:29 | The Four Arms
- **Visual:** `results/demo_assets/02_four_arms.png` (`1920x1080`)
- **Spoken numbers traced:**
  - `Four` rule detectors (`Login`, `Device`, `Support`, `Transaction`) -> `src/rta/detectors.py`, `docs/ARCHITECTURE.md`
  - `score 2 or higher` write gate -> `src/rta/arms.py` (`WRITE_SCORE_GATE = 2`)
  - `25-event lag` delayed Analyst -> `configs/dev.json` (`confirmation_delay_events: 25`), `docs/PREREG.md`
  - `Four` architectures (Arms A, B, C, D) -> `src/rta/arms.py`, `docs/ARCHITECTURE.md`
  - `at most one benign step-up per hundred benign accounts` (`<= 1.0 / 100`) -> `configs/dev.json` (`max_benign_stepup_per_100: 1.0`), `results/sealed_summary.md` Section 1
- **Voiceover:**
  "Four simple rule detectors, Login, Device, Support, and Transaction, never see ground-truth labels. They write short risk notes when an event scores 2 or higher, and after a 25-event lag, a delayed Analyst promotes confirmed behavioral patterns into Meko Collective Memory. Four architectures run on byte-identical event streams. Arm A shares one Meko memory across all detectors. Arm B gives each detector its own isolated datapack. Arm C is a plain SQLite table of confirmed bad IPs, devices, phones, and payees, with no Meko. Arm D combines a Postgres entity table with shared Meko. Every arm is held to at most one benign step-up per hundred benign accounts."

---

## s3 | 1:29 to 2:19 | Live Replay: Shared Memory Catches a Rotated-Identifier Attacker
- **Visual:** `results/demo_assets/03_rotated_replay.mp4` (`1920x1080`, labeled "one recorded run, seed 101"; keyframe `results/demo_assets/03_rotated_replay.png`)
- **Spoken numbers traced:**
  - `seed 101`, `round 0` catch -> `results/adaptive_seed101_trace.json` (`seed: 101`, `sample_arm_c_sql_hit`: `ev_101_00067`, `round_idx: 0`)
  - `25%` Arm C adaptive catch rate -> `results/adaptive_seed101_trace.json` (`arm_c_adaptive.defense_catch_rate: 0.25`) and `results/sealed_summary.md` Section 5 (`0.250`)
  - `16.7%` frozen cross-play of C's learned policy vs C -> `results/sealed_summary.md` Section 5 cross-play matrix (row C, col C: `0.167`)
  - `91.7%` frozen cross-play of C's learned policy vs Arm A -> `results/adaptive_seed101_trace.json` (`arm_a_frozen_crossplay_from_c.defense_catch_rate: 0.9167`) and `results/sealed_summary.md` Section 5 (row C, col A: `0.917`)
  - `6 rounds` / `100%` catch rate on Arm A's own adaptive run -> `results/adaptive_seed101_trace.json` (`arm_a_adaptive.defense_catch_rate: 1.0`, `recovery.rounds: 6`, `censored: true`) and `results/sealed_summary.md` Section 5 (`1.000`, `6 (censored)`)
- **Voiceover:**
  "Here's sealed seed 101, with an attacker that reacts to getting blocked. Arm C catches it in round 0. Then it switches to brand-new IPs, devices, phones, and payees, and walks right past the blocklist. Arm C drops to a 25% catch rate, and in frozen cross-play the attacker drives C down to 16.7%. Now replay that same learned policy, frozen, against Arm A's shared Meko memory. Every identifier is new, so exact-key lookup finds nothing, but the detectors match the promoted behavioral pattern and catch 91.7%. And when the attacker adapts to Arm A directly, it never recovers across all 6 rounds: a 100% catch rate."

---

## s4 | 2:19 to 3:05 | The Sealed Headline Table
- **Visual:** `results/demo_assets/04_sealed_headline.png` (`1920x1080`)
- **Spoken numbers traced:**
  - `30 sealed worlds`, `360 attacks, 150 of them unseen MFA fatigue`, `zero benign step-ups` -> `results/sealed_summary.md` Section 1 (`freeze-v2`, seeds `101..130`, `FAR = 0.00` across all 4 arms)
  - Rotated recall: `1.0` (Arm A and Arm D), `0.622` (Arm B), `0.089` (Arm C) -> `results/sealed_summary.md` Section 1
  - Unseen MFA fatigue recall: `1.0` (Arm A and Arm D), `0.833` (Arm B), `zero` (`0.000`, Arm C) -> `results/sealed_summary.md` Section 1
  - `40%` all-search drop stress test: `0.963` rotation, `0.993` MFA fatigue -> `results/sealed_miss_sensitivity.json` (`arms.A_040.rotation.mean: 0.963`, `arms.A_040.heldout.mean: 0.9933`) and `results/sealed_summary.md` Section 6
- **Voiceover:**
  "These aren't cherry-picked seeds. We froze the rules and pre-registered a held-out attack family, MFA prompt fatigue, that never appears in dev seeds. Across 30 sealed worlds, 360 attacks, 150 of them unseen MFA fatigue, all four arms stay at zero benign step-ups. On rotated attacks, shared Meko and hybrid D hit 1.0 recall, against 0.622 for isolated Meko and 0.089 for SQLite. On unseen MFA fatigue, it's 1.0, against 0.833 isolated and zero for SQLite. Drop 40% of all Meko searches, and Arm A still holds 0.963 on rotation and 0.993 on MFA fatigue."

---

## s5 | 3:05 to 3:50 | Honest Limits
- **Visual:** `results/demo_assets/05_honest_limits.png` (`1920x1080`)
- **Spoken numbers traced:**
  - `0.933` tie between Arm A and Arm D on sealed worlds -> `results/sealed_summary.md` Section 1 (`0.933` vs `0.933`)
  - `1.0` to `zero` (`0.000`) on quiet-reuse slice under frozen weights (`+2.0` Meko exact-ID vs `+3.5` SQL) -> `results/quiet_reuse_summary.md` (`freeze-v3`, seeds `201..230`)
  - `0.980` quiet-reuse recall, `0.925` overall vs Arm D `0.928`, `zero` false alarms (`0.00`) -> `results/quiet_reuse_weight_sensitivity.json` (`metrics.quiet_reuse_recall.mean: 0.98`, `metrics.overall_recall.mean: 0.925`, `metrics.benign_stepups_per_100.mean: 0.0`) and `results/quiet_reuse_summary.md`
  - `top five` (`limit=5`) Meko search variance on seeds 206 and 227 -> `src/rta/arms.py:222` (`limit=5`), `results/quiet_reuse_weight_sensitivity.json` (`per_seed`)
- **Voiceover:**
  "Now the honest limits. Every event and attack here is synthetic and author-written, so this tests the memory mechanism, not production bank traffic. And it doesn't show a recall need for Postgres. On the sealed worlds, Meko-only Arm A and hybrid Arm D tie at 0.933. On a quiet-reuse slice, D beat A on recall, 1.0 to zero, but only because our frozen weights gave Meko exact-ID hits +2.0 while SQL got +3.5. Equalize that, and Arm A reaches 0.980 quiet-reuse recall and 0.925 overall, against D's 0.928, with zero false alarms. That's one run, since Meko's top five sometimes misses the reused ID. Determinism, auditability, cost, and latency weren't tested head to head."

---

## s6 | 3:50 to 4:31 | Live Meko Cloud and AMP Postgres Runs
- **Visual:** `results/demo_assets/06_cloud_and_amp.png` (`1920x1080`)
- **Visual-only note:** Slide 06 also displays extra Cloud and AMP details that the narration skips for pacing: `212` live Cloud calls in `119 s` wall, `103/1,000` free searches, `80/10,000` adds, `6/10` datapacks (`results/cloud/meko_usage.json`, `results/cloud/live_call_timings.json`, `results/cloud/cloud_usage.md`), plus AMP `PostgreSQL 18.2`, `541 s` wall, `119.7 ms` median / `167.3 ms` p90 inserts, `112.4 ms` median / `160.1 ms` p90 selects, and clean table teardown (`results/amp/amp_arm_d_results.json`).
- **Spoken numbers traced:**
  - `1,000 events` parity replay -> `configs/cloud_demo.json` (`parity_events: 1000`), `results/cloud/cloud_parity_report.json`
  - `Kill-Check 3`: `7` disagreements out of `1,566` decisions, `0.45%` against `10%` limit, all `7` local `BLOCK` vs Cloud `STEP_UP` -> `results/cloud/cloud_parity_report.json` (`disagreements: 7`, `compared_decisions: 1566`, `disagreement_rate: 0.0045`, `tolerance: 0.1`) and `results/kill_checks.md`
  - `785 millisecond` median `memory_search` latency from `one` US-East client -> `results/cloud/live_call_timings.json` (median of `memory_search` = `785 ms`) and `results/cloud/cloud_usage.md`
  - `30 sealed seeds`, `4,249` queries, `zero` parity mismatches against SQLite -> `results/amp/amp_arm_d_results.json` (`n_seeds: 30`, `queries.total_queries: 4249`, `total_sqlite_parity_mismatches: 0`)
- **Voiceover:**
  "Finally, the hosted runs. On Meko Cloud Free, our live parity run replayed 1,000 events and passed Kill-Check 3: 7 disagreements out of 1,566 decisions, 0.45% against a 10% limit, and all 7 were local BLOCK versus Cloud STEP_UP on attacks. Memory search had a 785 millisecond median from one US-East client. We also ran the SQL half of Arm D on real Meko Cloud AMP Postgres across all 30 sealed seeds: 4,249 queries and zero parity mismatches against SQLite. The local results reproduce with make test and make demo, and the hosted results are committed in the repo. Thanks for watching."

---

## Closing Card (4:31 to 4:36 | 5 s)
- **Visual:** Closing card (`1920x1080`)
- **Voiceover:** (silent / outro)
