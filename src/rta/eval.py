"""Evaluation engine: replay lane, adaptive lane, cross-play matrix, bootstrap CIs, and reports."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from rta.agents import DETECTOR_EVENT_MAP, DecisionRecord
from rta.arms import ARM_LABELS, DEFAULT_THRESHOLDS, ArmRunResult, DefenseArm
from rta.attacker import AdaptiveAttacker, BanditPolicySnapshot
from rta.entity_store import EntityStore, PostgresEntityStore, SQLiteEntityStore
from rta.generator import (
    DEV_ATTACK_FAMILIES,
    HELDOUT_FAMILY,
    GeneratedWorld,
    build_attack_incident,
    generate_background_stream,
    is_sealed_seed,
    world_events_sha256,
)
from rta.meko_client import MekoClient
from rta.scrub import scrub_data


@dataclass
class SeedMetrics:
    seed: int
    arm: str
    arm_label: str
    overall_recall: float
    reuse_recall: float
    rotation_recall: float
    heldout_recall: float | None
    benign_stepups_per_100: float
    mean_lead_time_min: float
    cross_agent_only_catches: int
    traced_decisions: int
    events_sha256: str


def bootstrap_ci(
    values: list[float],
    n_resamples: int = 2000,
    seed: int = 20261208,
) -> dict[str, float]:
    """Whole-seed bootstrap 95% confidence interval (never resamples individual events)."""
    if not values:
        return {"mean": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": 0}
    arr = np.asarray(values, dtype=np.float64)
    if len(arr) == 1:
        v = float(arr[0])
        return {"mean": round(v, 4), "ci_low": round(v, 4), "ci_high": round(v, 4), "n": 1}
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(arr), size=(n_resamples, len(arr)))
    means = arr[idx].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return {
        "mean": round(float(arr.mean()), 4),
        "ci_low": round(float(lo), 4),
        "ci_high": round(float(hi), 4),
        "n": int(len(arr)),
    }


def paired_bootstrap_diff(
    values_a: list[float],
    values_b: list[float],
    n_resamples: int = 2000,
    seed: int = 20261208,
) -> dict[str, float]:
    """Paired whole-seed bootstrap CI for (values_a - values_b)."""
    if len(values_a) != len(values_b):
        raise ValueError("Paired bootstrap requires equal-length per-seed vectors")
    diffs = [float(a) - float(b) for a, b in zip(values_a, values_b, strict=True)]
    return bootstrap_ci(diffs, n_resamples=n_resamples, seed=seed)


def compute_seed_metrics(
    world: GeneratedWorld,
    run_res: ArmRunResult,
    single_detector_caught_ids: set[str] | None = None,
) -> SeedMetrics:
    """Compute recall, FAR, lead time, and cross-agent-only catches for one world run."""
    gt = world.ground_truth
    incidents: list[dict[str, Any]] = gt["incidents"]
    benign_accounts = set(gt["benign_accounts"])

    caught_event_ts: dict[str, int] = {}
    flagged_benign_accounts: set[str] = set()
    for rec in run_res.decisions:
        if rec.action in {"STEP_UP", "BLOCK"}:
            prev = caught_event_ts.get(rec.event_id)
            if prev is None or rec.timestamp_min < prev:
                caught_event_ts[rec.event_id] = rec.timestamp_min
            if rec.account_id in benign_accounts:
                flagged_benign_accounts.add(rec.account_id)

    event_ts_map = {e["event_id"]: int(e["timestamp_min"]) for e in world.events}

    caught_all = 0
    reuse_total = 0
    reuse_caught = 0
    rot_total = 0
    rot_caught = 0
    heldout_total = 0
    heldout_caught = 0
    lead_times: list[float] = []
    cross_only = 0

    for inc in incidents:
        inc_eids = inc["event_ids"]
        hit_times = [caught_event_ts[eid] for eid in inc_eids if eid in caught_event_ts]
        caught = len(hit_times) > 0
        if caught:
            caught_all += 1
            tx_ts = event_ts_map.get(inc["transfer_event_id"], hit_times[0])
            lead = max(0.0, float(tx_ts - min(hit_times)))
            lead_times.append(lead)
            if (
                single_detector_caught_ids is not None
                and inc["attack_id"] not in single_detector_caught_ids
            ):
                cross_only += 1

        if inc["tactic"] == "identifier_reuse":
            reuse_total += 1
            if caught:
                reuse_caught += 1
        else:
            rot_total += 1
            if caught:
                rot_caught += 1

        if inc["family"] == HELDOUT_FAMILY:
            heldout_total += 1
            if caught:
                heldout_caught += 1

    n_benign = max(1, len(benign_accounts))
    benign_per_100 = (len(flagged_benign_accounts) / n_benign) * 100.0

    return SeedMetrics(
        seed=world.seed,
        arm=run_res.arm,
        arm_label=run_res.arm_label,
        overall_recall=caught_all / max(1, len(incidents)),
        reuse_recall=reuse_caught / max(1, reuse_total),
        rotation_recall=rot_caught / max(1, rot_total),
        heldout_recall=(heldout_caught / heldout_total) if heldout_total > 0 else None,
        benign_stepups_per_100=round(benign_per_100, 4),
        mean_lead_time_min=round(float(np.mean(lead_times)), 2) if lead_times else 0.0,
        cross_agent_only_catches=cross_only,
        traced_decisions=len(run_res.traced_decisions),
        events_sha256=world_events_sha256(world.events),
    )


def run_replay_world(
    world: GeneratedWorld,
    arm: str,
    run_id: str,
    meko_factory: Callable[[str], MekoClient | None],
    entity_store_factory: Callable[[str], EntityStore | None],
    playbooks_dir: Path | None = None,
    confirmation_delay_events: int = 25,
    thresholds: tuple[float, float] | None = None,
    active_detectors: set[str] | None = None,
    upload_playbooks: bool = True,
    max_events: int | None = None,
    simulated_retrieval_miss_rate: float = 0.0,
    require_empty_datapacks: bool = True,
    meko_exact_id_boost: float = 2.0,
) -> ArmRunResult:
    """Replay a generated world through one arm with delayed Analyst confirmations."""
    step_up_th, block_th = thresholds if thresholds is not None else DEFAULT_THRESHOLDS[arm]
    meko = meko_factory(arm) if arm in {"A", "B", "D"} else None
    store = entity_store_factory(arm) if arm in {"C", "D"} else None

    defense = DefenseArm(
        arm=arm,
        run_id=run_id,
        meko=meko,
        entity_store=store,
        playbooks_dir=playbooks_dir,
        step_up_threshold=step_up_th,
        block_threshold=block_th,
        active_detectors=active_detectors,
        upload_playbooks=upload_playbooks,
        simulated_retrieval_miss_rate=simulated_retrieval_miss_rate,
        require_empty_datapacks=require_empty_datapacks,
        meko_exact_id_boost=meko_exact_id_boost,
    )

    events = world.events[:max_events] if max_events is not None else world.events
    event_index_by_id = {ev["event_id"]: idx for idx, ev in enumerate(events)}

    # Schedule delayed confirmations strictly by event index + fixed lag.
    # Only observable account_id and entities are passed (never family/attack_id/tactic).
    confirm_schedule: dict[int, list[dict[str, Any]]] = {}
    for inc in world.ground_truth["incidents"]:
        last_eid = inc["event_ids"][-1]
        if last_eid in event_index_by_id:
            fire_idx = min(len(events) - 1, event_index_by_id[last_eid] + confirmation_delay_events)
            confirm_schedule.setdefault(fire_idx, []).append(
                {
                    "account_id": inc["account_id"],
                    "entities_used": [(e[0], e[1]) for e in inc["entities_used"]],
                }
            )

    all_decisions: list[DecisionRecord] = []
    for idx, ev in enumerate(events):
        all_decisions.extend(defense.process_event(ev))
        if idx in confirm_schedule:
            for item in confirm_schedule[idx]:
                defense.confirm_incident_delayed(
                    account_id=item["account_id"],
                    entities_used=item["entities_used"],
                    confirmed_at_min=int(ev["timestamp_min"]),
                )

    result = defense.finalize_world(seed=world.seed, decisions=all_decisions)
    if store is not None:
        store.close()
    return result


def compute_single_detector_union(
    world: GeneratedWorld,
    step_up_threshold: float,
    block_threshold: float,
) -> set[str]:
    """Replay each of the 4 detectors alone (no memory sharing) and return caught attack_ids."""
    caught_ids: set[str] = set()
    for det in DETECTOR_EVENT_MAP:
        res = run_replay_world(
            world=world,
            arm="C",
            run_id=f"solo-{det}-s{world.seed}",
            meko_factory=lambda _a: None,
            entity_store_factory=lambda _a: SQLiteEntityStore(":memory:"),
            thresholds=(step_up_threshold, block_threshold),
            active_detectors={det},
            upload_playbooks=False,
        )
        flagged_eids = {d.event_id for d in res.decisions if d.action in {"STEP_UP", "BLOCK"}}
        for inc in world.ground_truth["incidents"]:
            if any(eid in flagged_eids for eid in inc["event_ids"]):
                caught_ids.add(inc["attack_id"])
    return caught_ids


def calibrate_thresholds_on_dev(
    dev_worlds: list[GeneratedWorld],
    arms: list[str],
    meko_factory: Callable[[str], MekoClient | None],
    entity_store_factory: Callable[[str], EntityStore | None],
    max_benign_stepup_per_100: float = 1.0,
) -> dict[str, tuple[float, float]]:
    """Select lowest step-up threshold per arm keeping benign FAR <= cap on dev worlds."""
    candidates = [3.2, 3.5, 3.8, 4.1, 4.4]
    frozen: dict[str, tuple[float, float]] = {}
    sample_worlds = dev_worlds[:3]
    for arm in arms:
        chosen = DEFAULT_THRESHOLDS[arm]
        for cand in candidates:
            max_far = 0.0
            for w in sample_worlds:
                res = run_replay_world(
                    world=w,
                    arm=arm,
                    run_id=f"cal-{arm}-s{w.seed}",
                    meko_factory=meko_factory,
                    entity_store_factory=entity_store_factory,
                    thresholds=(cand, round(cand + 0.8, 2)),
                    upload_playbooks=False,
                )
                m = compute_seed_metrics(w, res)
                max_far = max(max_far, m.benign_stepups_per_100)
            if max_far <= max_benign_stepup_per_100:
                chosen = (cand, round(cand + 0.8, 2))
                break
        frozen[arm] = chosen
    return frozen


def run_adaptive_world(
    seed: int,
    arm: str,
    run_id: str,
    meko_factory: Callable[[str], MekoClient | None],
    entity_store_factory: Callable[[str], EntityStore | None],
    playbooks_dir: Path | None = None,
    n_customers: int = 300,
    target_events: int = 2000,
    thresholds: tuple[float, float] | None = None,
    attacker_reads_enabled: bool = True,
    frozen_policy: BanditPolicySnapshot | None = None,
    upload_playbooks: bool = True,
    return_decisions: bool = False,
) -> dict[str, Any]:
    """Run one 6-round adaptive lane world where the bandit Attacker reacts to blocks."""
    customers, infra, bg_events, _ = generate_background_stream(
        seed=seed, n_customers=n_customers, target_events=target_events
    )
    step_up_th, block_th = thresholds if thresholds is not None else DEFAULT_THRESHOLDS[arm]
    meko = meko_factory(arm) if arm in {"A", "B", "D"} else None
    store = entity_store_factory(arm) if arm in {"C", "D"} else None

    defense = DefenseArm(
        arm=arm,
        run_id=run_id,
        meko=meko,
        entity_store=store,
        playbooks_dir=playbooks_dir,
        step_up_threshold=step_up_th,
        block_threshold=block_th,
        upload_playbooks=upload_playbooks,
    )

    atk_dp = None
    atk_cid = None
    if meko is not None:
        atk_dp = meko.ensure_datapack(f"rta-{run_id}-attacker")
        atk_cid = meko.ensure_conversation(
            atk_dp, "rta_attacker", f"rta-{run_id}-attacker-conv"
        )

    attacker = AdaptiveAttacker(
        seed=seed,
        meko=meko,
        datapack_id=atk_dp,
        conversation_id=atk_cid,
        reads_enabled=attacker_reads_enabled,
    )

    atk_rng = np.random.default_rng(seed * 2017 + 19)
    victim_start = 200 if n_customers >= 220 else max(0, n_customers - 20)
    victim_indices = list(range(victim_start, n_customers))
    atk_rng.shuffle(victim_indices)

    bg_by_round: dict[int, list[dict[str, Any]]] = {r: [] for r in range(6)}
    for ev in bg_events:
        bg_by_round[int(ev["round_idx"])].append(ev)

    all_decisions: list[DecisionRecord] = []
    all_events: list[dict[str, Any]] = []
    round_trajectories: list[dict[str, Any]] = []
    tactic_sequence: list[str] = []

    victim_cursor = 0
    seq_cursor = 0
    for r_idx in range(6):
        round_incidents: list[dict[str, Any]] = []
        round_events = list(bg_by_round[r_idx])

        for slot_idx in range(2):
            if frozen_policy is not None:
                slot_rng = np.random.default_rng(seed * 100000 + r_idx * 100 + slot_idx)
                tactic = frozen_policy.choose_tactic(slot_rng, r_idx, slot_idx)
            else:
                tactic = attacker.choose_tactic(r_idx, slot_idx)
            tactic_sequence.append(tactic)

            if is_sealed_seed(seed) and r_idx >= 1 and slot_idx == 1:
                family = HELDOUT_FAMILY
            else:
                family = DEV_ATTACK_FAMILIES[(r_idx * 2 + slot_idx + seed) % len(DEV_ATTACK_FAMILIES)]

            victim = customers[victim_indices[victim_cursor % len(victim_indices)]]
            victim_cursor += 1
            start_min = int(
                r_idx * 1440 + (220 if slot_idx == 0 else 760) + int(atk_rng.integers(0, 60))
            )
            inc_events, inc_gt = build_attack_incident(
                rng=atk_rng,
                seed=seed,
                customer=victim,
                infra=infra,
                round_idx=r_idx,
                slot_idx=slot_idx,
                family=family,
                tactic=tactic,
                start_min=start_min,
                id_prefix=f"tmp_{r_idx}_{slot_idx}",
            )
            round_incidents.append(inc_gt)
            round_events.extend(inc_events)

        # Break same-minute ties with a seeded shuffle and renumber into one shared opaque ID space.
        tie_order = atk_rng.permutation(len(round_events))
        indexed = list(enumerate(round_events))
        indexed.sort(key=lambda pair: (pair[1]["timestamp_min"], int(tie_order[pair[0]])))
        round_events = [ev for _, ev in indexed]
        id_remap: dict[str, str] = {}
        for ev in round_events:
            old_id = str(ev["event_id"])
            opaque_id = f"ev_{seed}_{seq_cursor:05d}"
            seq_cursor += 1
            id_remap[old_id] = opaque_id
            ev["event_id"] = opaque_id
        for inc in round_incidents:
            inc["event_ids"] = [id_remap[eid] for eid in inc["event_ids"]]
            inc["transfer_event_id"] = id_remap[inc["transfer_event_id"]]
        round_decisions: list[DecisionRecord] = []
        for ev in round_events:
            if return_decisions:
                all_events.append(ev)
            round_decisions.extend(defense.process_event(ev))
        all_decisions.extend(round_decisions)

        caught_eids: dict[str, int] = {}
        for d in round_decisions:
            if d.action in {"STEP_UP", "BLOCK"}:
                if d.event_id not in caught_eids or d.timestamp_min < caught_eids[d.event_id]:
                    caught_eids[d.event_id] = d.timestamp_min

        ev_ts = {e["event_id"]: int(e["timestamp_min"]) for e in round_events}
        round_caught = 0
        round_leads: list[float] = []
        for inc in round_incidents:
            hits = [caught_eids[eid] for eid in inc["event_ids"] if eid in caught_eids]
            caught = len(hits) > 0
            if caught:
                round_caught += 1
                tx_ts = ev_ts.get(inc["transfer_event_id"], hits[0])
                round_leads.append(max(0.0, float(tx_ts - min(hits))))
            attacker.record_outcome(
                round_idx=r_idx,
                slot_idx=inc["slot_idx"],
                tactic=inc["tactic"],
                caught=caught,
            )
            defense.confirm_incident_delayed(
                account_id=inc["account_id"],
                entities_used=[(e[0], e[1]) for e in inc["entities_used"]],
                confirmed_at_min=(r_idx + 1) * 1440 - 1,
            )

        round_trajectories.append(
            {
                "round_idx": r_idx,
                "attacks": len(round_incidents),
                "caught": round_caught,
                "attacker_success_rate": round(1.0 - round_caught / max(1, len(round_incidents)), 4),
                "mean_lead_time_min": round(float(np.mean(round_leads)), 2) if round_leads else 0.0,
                "tactics": [inc["tactic"] for inc in round_incidents],
            }
        )

    final_res = defense.finalize_world(seed=seed, decisions=all_decisions)
    if store is not None:
        store.close()

    total_caught = sum(rt["caught"] for rt in round_trajectories)
    total_attacks = sum(rt["attacks"] for rt in round_trajectories)
    out = {
        "arm": arm,
        "arm_label": ARM_LABELS[arm],
        "seed": seed,
        "round_trajectories": round_trajectories,
        "tactic_sequence": tactic_sequence,
        "attacker_success_rate": round(1.0 - total_caught / max(1, total_attacks), 4),
        "defense_catch_rate": round(total_caught / max(1, total_attacks), 4),
        "recovery": attacker.rounds_to_recovery(max_rounds=6),
        "frozen_policy": attacker.freeze_policy(source_arm=arm),
        "traced_decisions": final_res.traced_decisions,
        "promoted_pattern_count": final_res.promoted_pattern_count,
        "playbook_uploads": final_res.playbook_uploads,
        "selflearning_status": final_res.selflearning_status,
        "artifact_meta": final_res.artifact_meta,
    }
    if return_decisions:
        out["decisions"] = all_decisions
        out["events"] = all_events
    return out


def compute_tactic_divergence(seq_a: list[str], seq_b: list[str]) -> float:
    """Fraction of decision slots where two adaptive runs chose different tactics."""
    if not seq_a or len(seq_a) != len(seq_b):
        return 0.0
    diffs = sum(1 for a, b in zip(seq_a, seq_b, strict=True) if a != b)
    return round(diffs / len(seq_a), 4)


def compare_parity_decisions(
    decisions_a: list[DecisionRecord],
    decisions_b: list[DecisionRecord],
) -> dict[str, Any]:
    """Compare event-by-event decisions between local Meko and Cloud Meko runs."""
    map_a = {(d.event_id, d.detector): d.action for d in decisions_a}
    map_b = {(d.event_id, d.detector): d.action for d in decisions_b}
    common = sorted(set(map_a.keys()) & set(map_b.keys()))
    if not common:
        return {"compared": 0, "disagreements": 0, "disagreement_rate": 0.0}
    disagree = sum(1 for k in common if map_a[k] != map_b[k])
    return {
        "compared": len(common),
        "disagreements": disagree,
        "disagreement_rate": round(disagree / len(common), 4),
    }


def make_entity_store_factory(pg_dsn: str = "") -> Callable[[str], EntityStore | None]:
    """Create SQLite store for Arm C and Postgres store (if DSN set, else SQLite stand-in) for Arm D."""

    def factory(arm: str) -> EntityStore | None:
        if arm == "C":
            return SQLiteEntityStore(":memory:")
        if arm == "D":
            if pg_dsn:
                return PostgresEntityStore(pg_dsn, table_prefix="rta_arm_d")
            return SQLiteEntityStore(":memory:")
        return None

    return factory


def render_walkthroughs_markdown(
    traced_decisions: list[DecisionRecord],
    min_count: int = 3,
) -> str:
    """Render at least 3 non-technical 'explain this decision' walkthroughs from real traces."""
    ranked = sorted(
        traced_decisions,
        key=lambda d: (
            1 if d.action == "BLOCK" else 0,
            1 if d.pattern_hits else 0,
            1 if d.playbook_hit else 0,
            1 if d.entity_hits else 0,
            d.composite_score,
        ),
        reverse=True,
    )
    selected = ranked[: max(min_count, 3)]
    lines = [
        "# Explain This Decision: Plain-English Walkthroughs",
        "",
        "These walkthroughs are generated directly from recorded Meko decision traces "
        "(templated with `ANALYST_LLM=off`, zero paid LLM calls).",
        "",
    ]
    for idx, rec in enumerate(selected, start=1):
        lines.extend(
            [
                f"## Walkthrough {idx}: {rec.action} on `{rec.event_type}` (`{rec.event_id}`)",
                "",
                f"- **Account**: `{rec.account_id}` at minute `{rec.timestamp_min}` (round {rec.round_idx})",
                f"- **Triggering detector**: `{rec.detector}` (local score {rec.local_score}, composite score {rec.composite_score:.2f})",
                f"- **What happened**: {', '.join(rec.cues) if rec.cues else 'baseline activity'}",
                f"- **Entity table lookup (+{rec.entity_boost:.2f})**: "
                + ("; ".join(rec.entity_hits) if rec.entity_hits else "none"),
                f"- **Shared signal memory (+{rec.signal_boost:.2f})**: "
                + ("; ".join(rec.signal_hits[:2]) if rec.signal_hits else "none"),
                f"- **Confirmed pattern memory (+{rec.pattern_boost:.2f})**: "
                + ("; ".join(rec.pattern_hits[:2]) if rec.pattern_hits else "none"),
                f"- **Playbook guidance**: {rec.playbook_hit or 'not queried (STEP_UP tier)'}",
                f"- **Summary**: {rec.explanation}",
                "",
            ]
        )
    return "\n".join(lines)


def write_scrubbed_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = scrub_data(payload)
    path.write_text(json.dumps(cleaned, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_scrubbed_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cleaned = scrub_data(text)
    path.write_text(str(cleaned), encoding="utf-8")
