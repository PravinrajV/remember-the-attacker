# Demo Script: Remember the Attacker (Under 5 Minutes)

Target runtime: **4:55** (strictly under 5:00). Recorded and uploaded by the owner after live Cloud runs.

---

## 0:00 to 0:15 | Title and Hook
- **On screen:** Repository `README.md` title and architecture banner.
- **Visual source:** `README.md`
- **Narration:** "Most fraud demos test defenses against a static replay. Remember the Attacker tests an attacker that reacts to its own blocks, and measures whether shared behavioral memory in Meko keeps catching takeovers when identifiers rotate or an attack family changes."

---

## 0:15 to 0:45 | One Victim's SIM Swap in Four Events
- **On screen:** Terminal printing one synthetic SIM swap sequence from seed 1 (support contact with SIM port flag, password reset from unfamiliar IP, new device enrollment, rapid new payee + large transfer), alongside a benign real SIM upgrade from home IP.
- **Visual source:**
  ```bash
  PYTHONPATH=src python -c "from rta.generator import generate_world; w=generate_world(1); inc=[i for i in w.ground_truth['incidents'] if i['family']=='sim_swap'][0]; evs={e['event_id']:e for e in w.events}; print('\n'.join(f\"{evs[eid]['timestamp_min']}m {evs[eid]['event_type']} ip={evs[eid]['ip_address']} amt={evs[eid]['amount_usd']}\" for eid in inc['event_ids']))"
  ```
- **Narration:** "Here's a single synthetic victim's SIM swap in four events: a carrier port indicator on support, a password reset from an unfamiliar IP, a new device enrollment, and a large transfer to a brand-new payee. Crucially, the event stream carries zero labels or attack family names. Detectors only see raw observables."

---

## 0:45 to 1:30 | The Arena (Detectors, Analyst, Attacker, Datapacks)
- **On screen:** Architecture diagram in `docs/ARCHITECTURE.md` and the live Meko web UI showing the `rta-` datapacks (`signals`, `patterns` with uploaded playbooks, `attacker`).
- **Visual source:** `docs/ARCHITECTURE.md` and `http://127.0.0.1:7777` (or Meko Cloud UI after owner run)
- **Narration:** "Four rule-based detectors watch Login, Device, Support, and Transaction. They only write short plain-English risk sentences at score 2 or above, and only query memory on identity or money events at score 1 or above to stay inside Meko's Free quota. After a fixed confirmation lag, the Analyst gathers evidence with `context_search`, writes a confirmed behavioral pattern, and promotes it to Collective Memory with `memory_promote`. Meanwhile, a seeded bandit Attacker reads its own Meko datapack to pivot tactics whenever it gets blocked."

---

## 1:30 to 2:30 | Replay Lane, Held-Out Family, and Confidence Intervals
- **On screen:** Terminal running `make demo` (or showing `results/replay_primary.md` and `results/replay_secondary.md`, plus sealed `mfa_fatigue` results once run).
- **Visual source:** `make demo` -> `results/replay_primary.md`, `results/replay_secondary.md` (and `results/sealed/replay_primary.md` once `freeze-v1` is run)
- **Narration:** "We compare four arms on byte-identical paired replay streams: Arm A with shared Meko, Arm B with four isolated detector datapacks, Arm C with a SQLite exact-key table only, and Arm D combining Postgres entity joins with Meko behavioral memory. Every arm is calibrated to at most one benign step-up per 100 benign accounts, and our measured false-alarm rate is 0.00 across all four arms. On rotated-identifier attacks across dev seeds 1 to 10, shared Meko and hybrid D reach 1.000 recall compared to 0.133 for the SQLite table and 0.233 for isolated Meko, a paired gain of +0.867 with a 95% whole-seed bootstrap CI of 0.800 to 0.922. Our pre-registered primary metric is the held-out `mfa_fatigue` family on sealed seeds 101 to 130, which never appears in dev seeds."

---

## 2:30 to 3:20 | Adaptive Lane, Trace, and Promoted Memory Behind the Catch
- **On screen:** `results/adaptive_trajectories.md`, `results/crossplay_matrix.md`, and `results/decision_walkthroughs.md` (plus the Meko conversation trace and promoted Collective Memory in Meko UI).
- **Visual source:** `results/adaptive_trajectories.md`, `results/crossplay_matrix.md`, `results/decision_walkthroughs.md`
- **Narration:** "Now let the attacker react live. Against the SQLite table, the attacker gets blocked in round 0, pivots to rotating IP, device, phone, and payee in round 1, and recovers immediately, dropping Arm C to 0.333 catch rate. Against shared Meko and hybrid D, the attacker rotates identifiers and shifts behavior too, yet the promoted Collective Memory pattern still catches every round, so the attacker never recovers across all 6 rounds. Opening a recorded BLOCK trace shows the exact plain-English reasoning, composite score, and promoted behavioral pattern behind the decision."

---

## 3:20 to 3:50 | The Entity Join and the Playbook Hit
- **On screen:** Walkthrough 1 in `results/decision_walkthroughs.md` highlighting the SQL entity-table join (`confirmed bad ip=...`, `confirmed bad device=...`) alongside the retrieved `playbooks/` passage (`knowledgebase_search`).
- **Visual source:** `results/decision_walkthroughs.md` and `playbooks/mfa_fatigue_response.md`
- **Narration:** "Notice why we split responsibilities: on a BLOCK decision, Arm D combines exact Postgres entity joins for reused infrastructure with Meko's promoted behavioral patterns and retrieves the matching response playbook from Meko's knowledge base so an analyst sees both what matched and what remediation steps to take."

---

## 3:50 to 4:40 | Honest H1, H2, Finding, and Limits
- **On screen:** `results/replay_primary.md` (H1 reuse column and lead-time column in `results/replay_secondary.md`) and `results/kill_checks.md`.
- **Visual source:** `results/replay_primary.md`, `results/replay_secondary.md`, `results/kill_checks.md`
- **Narration:** "We also tested where Meko shouldn't be used alone. In our spike, exact account-ID recall@5 in semantic search was 0.596 locally and 0.45 on Cloud Free. On our H1 reuse test, the SQLite table matches shared Meko on recall at 0.700 and catches reuse attacks 16.6 minutes earlier on average, 48.7 minutes vs 32.1 minutes. That's our core finding: exact IDs belong in a SQL table, while behavioral patterns belong in Meko memory. Honest limits: attacks are synthetic and author-written, Arm D currently runs on a local Postgres stand-in with Meko Cloud AMP database connectivity unverified, and all explanations are deterministic templates with zero paid LLM calls."

---

## 4:40 to 4:55 | Close
- **On screen:** `README.md` Quick Start and `make test` green output.
- **Visual source:** Terminal showing `make lint && make test` passing.
- **Narration:** "Everything reproduces locally with `make demo`, `make test`, and a 70% Cloud quota guard. Remember the Attacker: exact keys in SQL, adaptive behavioral memory in Meko, and every decision explained."
