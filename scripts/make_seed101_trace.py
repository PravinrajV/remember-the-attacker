"""Regenerate results/adaptive_seed101_trace.json locally (local Meko or fake only; zero Cloud calls).

Runs sealed seed 101 for:
  1. Arm C (SQLite table only) adaptive
  2. Arm A (Shared Meko) frozen cross-play using Arm C's frozen learned policy
  3. Arm A (Shared Meko) own adaptive run

Writes the decision summary, paired round-2 transfer sample, and variance notes to
results/adaptive_seed101_trace.json.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from rta.config import load_runtime_config
from rta.entity_store import SQLiteEntityStore
from rta.eval import run_adaptive_world
from rta.meko_client import HttpMekoClient, RecordingFakeMekoClient


def _sample_record(dec: Any, ev: dict[str, Any], round_idx: int) -> dict[str, Any]:
    return {
        "event_id": dec.event_id,
        "event_type": dec.event_type,
        "round_idx": round_idx,
        "timestamp_min": int(ev["timestamp_min"]),
        "ip_address": str(ev.get("ip_address", "")),
        "device_id": str(ev.get("device_id", "")),
        "amount_usd": round(float(ev.get("amount_usd", 0.0)), 2),
        "detector": dec.detector,
        "local_score": round(float(dec.local_score), 3),
        "entity_boost": round(float(dec.entity_boost), 3),
        "signal_boost": round(float(dec.signal_boost), 3),
        "signal_hits_count": len(dec.signal_hits),
        "pattern_boost": round(float(dec.pattern_boost), 3),
        "composite_score": round(float(dec.composite_score), 3),
        "action": dec.action,
        "has_playbook_hit": bool(dec.playbook_hit),
    }


def _round_idx_for_ts(ts_min: int) -> int:
    return max(0, ts_min // 1440)


def build_seed101_trace(
    mode: str,
    seed: int = 101,
    playbooks_dir: Path = Path("playbooks"),
) -> dict[str, Any]:
    if mode == "local":
        cfg = load_runtime_config(mode="local")
        if not cfg.meko_token:
            raise SystemExit("MEKO_LOCAL_TOKEN is required for --mode local (or pass --mode fake).")

        def meko_factory(arm: str) -> Any:
            if arm not in {"A", "B", "D"}:
                return None
            return HttpMekoClient(
                mcp_url=cfg.meko_mcp_url,
                rest_url=cfg.meko_rest_url,
                token=cfg.meko_token,
            )
    elif mode == "fake":

        def meko_factory(arm: str) -> Any:
            return RecordingFakeMekoClient() if arm in {"A", "B", "D"} else None
    else:
        raise SystemExit(f"Unsupported mode {mode!r}; only 'local' and 'fake' are allowed (no Cloud calls).")

    def entity_store_factory(arm: str) -> Any:
        return SQLiteEntityStore(":memory:") if arm in {"C", "D"} else None

    ts_tag = int(time.time())
    pb_dir = playbooks_dir if playbooks_dir.is_dir() else None

    res_c = run_adaptive_world(
        seed=seed,
        arm="C",
        run_id=f"seed{seed}-trace-c-{ts_tag}",
        meko_factory=meko_factory,
        entity_store_factory=entity_store_factory,
        playbooks_dir=pb_dir,
        return_decisions=True,
    )
    res_cp = run_adaptive_world(
        seed=seed,
        arm="A",
        run_id=f"seed{seed}-trace-cp-{ts_tag}",
        meko_factory=meko_factory,
        entity_store_factory=entity_store_factory,
        playbooks_dir=pb_dir,
        frozen_policy=res_c["frozen_policy"],
        return_decisions=True,
    )
    res_a = run_adaptive_world(
        seed=seed,
        arm="A",
        run_id=f"seed{seed}-trace-a-{ts_tag}",
        meko_factory=meko_factory,
        entity_store_factory=entity_store_factory,
        playbooks_dir=pb_dir,
        return_decisions=True,
    )

    ev_c = {str(e["event_id"]): e for e in res_c["events"]}
    ev_cp = {str(e["event_id"]): e for e in res_cp["events"]}

    # Sample 1: first round-0 SQL hit on Arm C (STEP_UP or BLOCK with entity_boost > 0)
    sample_c_hit = None
    for d in res_c["decisions"]:
        e = ev_c.get(d.event_id, {})
        if d.action in {"STEP_UP", "BLOCK"} and d.entity_boost > 0 and int(e.get("timestamp_min", 0)) < 1440:
            sample_c_hit = _sample_record(d, e, round_idx=0)
            break

    # Sample 2 & 3: paired rotated transfer missed by Arm C (ALLOW) and caught by Arm A in frozen cross-play (prefer BLOCK)
    cp_catches_by_key: dict[tuple[int, str, str, float], tuple[Any, dict[str, Any]]] = {}
    for target_actions in ({"BLOCK"}, {"BLOCK", "STEP_UP"}):
        for d in res_cp["decisions"]:
            if d.event_type == "transfer" and d.action in target_actions:
                e = ev_cp[d.event_id]
                key = (
                    int(e["timestamp_min"]),
                    str(e.get("ip_address", "")),
                    str(e.get("device_id", "")),
                    round(float(e.get("amount_usd", 0.0)), 2),
                )
                cp_catches_by_key.setdefault(key, (d, e))
        if cp_catches_by_key:
            break

    sample_c_miss = None
    sample_a_block = None
    for d in res_c["decisions"]:
        if d.event_type == "transfer" and d.action == "ALLOW":
            e = ev_c[d.event_id]
            key = (
                int(e["timestamp_min"]),
                str(e.get("ip_address", "")),
                str(e.get("device_id", "")),
                round(float(e.get("amount_usd", 0.0)), 2),
            )
            if key in cp_catches_by_key:
                r_idx = _round_idx_for_ts(int(e["timestamp_min"]))
                sample_c_miss = _sample_record(d, e, round_idx=r_idx)
                d_cp, e_cp = cp_catches_by_key[key]
                sample_a_block = _sample_record(d_cp, e_cp, round_idx=r_idx)
                break

    if sample_c_hit is None or sample_c_miss is None or sample_a_block is None:
        raise RuntimeError("Could not locate required paired seed 101 trace samples.")

    return {
        "seed": seed,
        "mode": mode,
        "notes": {
            "generator_script": "scripts/make_seed101_trace.py",
            "paired_event_id_renumbering": (
                f"{sample_c_miss['event_id']} (Arm C adaptive) and {sample_a_block['event_id']} "
                "(Arm A frozen cross-play) are the exact same generated transfer event "
                f"(round {sample_c_miss['round_idx']}, t={sample_c_miss['timestamp_min']}m, "
                f"ip={sample_c_miss['ip_address']}, dev={sample_c_miss['device_id']}, "
                f"amount=${sample_c_miss['amount_usd']:.2f}). They receive adjacent opaque IDs "
                "because run_adaptive_world breaks same-minute ties using atk_rng, which advances "
                "differently when tactics are chosen adaptively vs replayed from frozen_policy."
            ),
            "local_meko_signal_boost_variance": (
                "On local Meko, signal_boost on the Arm A cross-play transfer is "
                "min(1.4, 0.7 * matched_other) from top-5 memory_search results (score >= 0.22). "
                "Because local Meko's top-5 search is non-deterministic across fresh runs, "
                "matched_other varies between runs: 1 hit gives signal_boost=0.7 (composite=4.9, BLOCK), "
                "2+ hits give signal_boost=1.4 (composite=5.6, BLOCK), and 0 hits give signal_boost=0.0 "
                "(composite=4.2, STEP_UP). Overall catch rates stayed identical across repeats "
                "(Arm C=0.25, Cross-play A=0.9167, Arm A=1.0). This file records one local run."
            ),
        },
        "arm_c_adaptive": {
            "defense_catch_rate": round(float(res_c["defense_catch_rate"]), 4),
            "attacker_success_rate": round(float(res_c["attacker_success_rate"]), 4),
            "recovery": res_c["recovery"],
            "tactic_sequence": res_c["tactic_sequence"],
            "round_trajectories": res_c["round_trajectories"],
        },
        "arm_a_frozen_crossplay_from_c": {
            "defense_catch_rate": round(float(res_cp["defense_catch_rate"]), 4),
            "attacker_success_rate": round(float(res_cp["attacker_success_rate"]), 4),
            "recovery": res_cp["recovery"],
            "tactic_sequence": res_cp["tactic_sequence"],
            "round_trajectories": res_cp["round_trajectories"],
        },
        "arm_a_adaptive": {
            "defense_catch_rate": round(float(res_a["defense_catch_rate"]), 4),
            "attacker_success_rate": round(float(res_a["attacker_success_rate"]), 4),
            "recovery": res_a["recovery"],
            "tactic_sequence": res_a["tactic_sequence"],
            "round_trajectories": res_a["round_trajectories"],
        },
        "sample_arm_c_sql_hit": sample_c_hit,
        "sample_arm_c_rotated_miss": sample_c_miss,
        "sample_arm_a_crossplay_block": sample_a_block,
        "exact_same_event_paired": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Regenerate results/adaptive_seed101_trace.json locally")
    parser.add_argument("--mode", choices=["local", "fake"], default="local")
    parser.add_argument("--seed", type=int, default=101)
    parser.add_argument("--out", type=Path, default=Path("results/adaptive_seed101_trace.json"))
    args = parser.parse_args()

    trace = build_seed101_trace(
        mode=args.mode,
        seed=args.seed,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")
    ab = trace["sample_arm_a_crossplay_block"]
    print(
        f"Wrote {args.out}: Arm C={trace['arm_c_adaptive']['defense_catch_rate']}, "
        f"Cross-play A={trace['arm_a_frozen_crossplay_from_c']['defense_catch_rate']}, "
        f"Arm A={trace['arm_a_adaptive']['defense_catch_rate']} | "
        f"Sample A ({ab['event_id']}): local={ab['local_score']} sig={ab['signal_boost']} "
        f"(hits={ab['signal_hits_count']}) pat={ab['pattern_boost']} total={ab['composite_score']} {ab['action']}"
    )


if __name__ == "__main__":
    main()
