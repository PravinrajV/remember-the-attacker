# Demo Script: Remember the Attacker (4:15)

Target runtime: **4:15** (under 4:30). Every number below is measured and traced to a committed results file. All visuals are rendered at `1920x1080` from committed results with zero Cloud calls via `scripts/demo_capture/render_assets.py`.

---

## 0:00 to 0:30 | 1. The Problem
- **Visual:** `results/demo_assets/01_problem_hook.png` (`1920x1080`)
- **Traced sources:** `src/rta/generator.py`, `results/sealed_summary.md` (Section 1: 300 customers, ~2,000 events/world, 12 attacks/world, 30 sealed worlds = 360 attacks, 150 of them unseen `mfa_fatigue`), `results/decision_walkthroughs.md`
- **Voiceover:**
  "Most fraud demos replay a static list of bad IPs and call it a day. Real account takeover rings don't sit still. The moment a bank blocks an IP, a device, or a mule payee, the attacker spins up fresh identifiers and comes right back, or switches to a different playbook like MFA prompt fatigue. I built Remember the Attacker to test whether shared behavioral memory in Meko keeps catching takeovers after the attacker rotates every identifier or changes tactics, while keeping false alarms near zero."

---

## 0:30 to 1:10 | 2. The Four Arms
- **Visual:** `results/demo_assets/02_four_arms.png` (`1920x1080`)
- **Traced sources:** `docs/ARCHITECTURE.md`, `src/rta/arms.py`, `results/sealed_summary.md` (Section 1)
- **Voiceover:**
  "The arena runs four simple rule detectors: Login, Device, Support, and Transaction. They never see ground-truth labels or attack names. They only write short risk sentences when a local event scores 2 or higher, and after a 25-event lag, a delayed Analyst promotes confirmed behavioral patterns into Meko Collective Memory. We compare four architectures on the exact same byte-identical event streams: Arm A uses shared Meko across all detectors. Arm B gives each detector its own isolated Meko datapack with no sharing. Arm C uses a plain SQLite table of confirmed bad IPs, devices, phones, and payees with no Meko. And Arm D combines a Postgres entity table with shared Meko. Every arm is calibrated to at most one benign step-up per hundred benign accounts."

---

## 1:10 to 2:00 | 3. Live Replay: Shared Memory Catches a Rotated-Identifier Attacker
- **Visual:** `results/demo_assets/03_rotated_replay.mp4` (`1920x1080` animated terminal replay, also saved as keyframe `results/demo_assets/03_rotated_replay.png`)
- **Traced sources:** `results/adaptive_seed101_trace.json` (real local seed 101 trace: Arm C Round 0 `ev_101_00067` STEP_UP at `4.40`; Round 2 rotated transfer `t=3218m`, `ip_198_37_80_98`, `$1,249.15` missed by Arm C at `2.70` ALLOW and blocked by Arm A in frozen cross-play at `5.60` BLOCK with `pattern_boost=2.20`), `results/sealed_summary.md` (Section 5: Arm C 0.250 catch rate / 1 round to recovery; frozen cross-play of C's learned policy scores 0.167 on C and 0.917 on A; Arm A's own adaptive run holds 1.000 across all 6 rounds censored)
- **Voiceover:**
  "Here's what happens when the attacker actually reacts to getting blocked on sealed seed 101. Against the SQLite table in Arm C, the attacker gets caught in round 0, switches to brand-new IPs, devices, phones, and payees, and walks right past the blocklist. Arm C drops to a 25% catch rate, and in frozen cross-play the attacker drives C down to 16.7%. Now replay that same rotated sequence, frozen, against Arm A's shared Meko memory. Every identifier is brand new, so exact-key lookup finds nothing, but the detectors match the promoted behavioral pattern from the earlier confirmed takeover and catch 91.7% of it. And when the attacker adapts to Arm A directly, it never recovers across all 6 rounds: a 100% catch rate."

---

## 2:00 to 2:50 | 4. The Sealed Headline Table
- **Visual:** `results/demo_assets/04_sealed_headline.png` (`1920x1080` table + grouped bar chart with 95% CIs)
- **Traced sources:** `results/sealed_summary.md` (`freeze-v2`, seeds 101 to 130, n=30; 360 attacks, 150 of them unseen `mfa_fatigue`; Overall, Reuse H1, Rotation H2, Held-Out `mfa_fatigue`, FAR, and cross-agent-only catches 9.20/12; Section 6 F6 post-hoc miss stress `results/sealed_miss_sensitivity.json`)
- **Voiceover:**
  "Those aren't cherry-picked seeds. We froze the rules and pre-registered a held-out attack family, MFA prompt fatigue, that never appears in dev seeds 1 to 30. Across 30 sealed worlds on tag freeze v2, that's 360 attacks, 150 of them unseen MFA fatigue incidents, all four arms stay at 0.00 benign step-ups per hundred benign accounts. On rotated attacks, shared Meko and hybrid D both hit 1.000 recall compared to 0.622 for isolated Meko and 0.089 for the SQLite table, a +0.911 gain over SQLite. On unseen MFA fatigue, shared Meko and hybrid D hit 1.000 compared to 0.833 for isolated Meko and 0.000 for SQLite. And 9.2 out of 12 attacks per world are only caught because detectors share context across agents. Even if we drop 40% of all Meko searches in a post-hoc stress test, Arm A still holds 0.963 on rotation and 0.993 on MFA fatigue."

---

## 2:50 to 3:35 | 5. Honest Limits
- **Visual:** `results/demo_assets/05_honest_limits.png` (`1920x1080` comparison chart)
- **Traced sources:** `results/sealed_summary.md` (`D - A = 0.000`), `results/quiet_reuse_summary.md` (`freeze-v3`, seeds 201 to 230, n=30), `results/quiet_reuse_weight_sensitivity.json` (`meko_exact_id_boost=3.5`: 0.980 quiet-reuse recall, 0.925 overall recall vs Arm D 0.928)
- **Voiceover:**
  "Now for the honest limits, because a good evaluation tells you what didn't hold up too. First, every event stream and attack here is synthetic and author-written, so this tests the memory mechanism, not production bank traffic. Second, on this arena, our experiments don't show a recall need for Postgres. On the sealed headline worlds, Meko-only Arm A and Postgres hybrid Arm D tie at 0.933. We built a follow-up quiet-reuse slice on seeds 201 to 230 where Arm D beat Arm A 1.000 to 0.000, but only because our frozen weights gave Meko exact-ID hits +2.0 against a 3.8 threshold while SQL got +3.5. When we equalize that weight to +3.5, Meko-only Arm A jumps to 0.980 quiet-reuse recall and 0.925 overall, matching Arm D's 0.928 at zero false alarms. Reruns of seeds 206 and 227 vary because Meko's top-5 sometimes misses the reused ID, so 0.980 is one sample. Possible SQL advantages like determinism, auditability, quota cost, or latency weren't tested head to head here."

---

## 3:35 to 4:15 | 6. Live Meko Cloud and AMP Postgres Runs
- **Visual:** `results/demo_assets/06_cloud_and_amp.png` (`1920x1080` Cloud parity + latency + AMP Postgres summary)
- **Traced sources:** `results/cloud/cloud_parity_report.json` (7/1,566 = 0.45% disagreement, Kill-Check 3 PASS), `results/cloud/cloud_usage.md` & `results/cloud/meko_usage.json` (103/1,000 searches, 6/10 datapacks), `results/cloud/live_call_timings.json` (212 calls, 119 s wall; `memory_search` 785 ms median / 1,037 ms p95; `memory_add` 397 ms median / 590 ms p95), and `results/amp/amp_arm_d_results.json` (30 sealed seeds, 4,249 queries, insert 119.7 ms median / 167.3 ms p90, select 112.4 ms median / 160.1 ms p90, 541 s wall, 0 SQLite parity mismatches, tables dropped, `PostgreSQL 18.2`)
- **Voiceover:**
  "Finally, we ran both hosted pieces for real. On Meko Cloud Free, our live cloud v2 parity run replayed 1,000 events and passed Kill-Check 3 with just 7 disagreements out of 1,566 decisions, or 0.45% against a 10% limit. All 7 were local BLOCK versus Cloud STEP_UP on attack events, with zero ALLOW flips. Across 212 live Cloud calls from one US-East client, network included, memory search had a 785 millisecond median and memory add took 397 milliseconds, finishing at 103 of 1,000 free searches and 6 of 10 datapacks. We also ran the SQL entity-store half of Arm D against real Meko Cloud AMP Postgres, server version PostgreSQL 18.2, from a Windows client across all 30 sealed seeds: 4,249 queries in 541 seconds, 119.7 millisecond median inserts, 112.4 millisecond median selects, zero parity mismatches against SQLite, and clean table teardown. The local tests and demo reproduce with make test and make demo, the freeze v2 numbers reproduce from the freeze v2 tag, and the Cloud and AMP runs need hosted accounts so their recorded results are committed in the repo. Thanks for watching."
