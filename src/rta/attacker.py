"""Seeded bandit attacker that reacts to its own blocks using Meko outcome memory."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from rta.generator import TACTICS
from rta.meko_client import MekoClient

OUTCOME_RE = re.compile(r"tactic=(\w+)\s+outcome=(\w+)")


@dataclass
class BanditPolicySnapshot:
    """Frozen tactic preference weights learned against one defense arm for cross-play."""

    source_arm: str
    seed: int
    tactic_successes: dict[str, int]
    tactic_trials: dict[str, int]

    def choose_tactic(self, rng: np.random.Generator, round_idx: int, slot_idx: int) -> str:
        if round_idx == 0 and slot_idx == 0:
            return "identifier_reuse"
        scores: list[tuple[float, str]] = []
        for tactic in TACTICS:
            n = max(1, self.tactic_trials.get(tactic, 0))
            s = self.tactic_successes.get(tactic, 0)
            rate = (s + 0.5) / (n + 1.0)
            jitter = float(rng.uniform(0.0, 0.05))
            scores.append((rate + jitter, tactic))
        scores.sort(key=lambda pair: pair[0], reverse=True)
        return scores[0][1]


@dataclass
class AdaptiveAttacker:
    """Seeded bandit attacker reading and writing outcomes in its own Meko datapack."""

    seed: int
    meko: MekoClient | None = None
    datapack_id: str | None = None
    conversation_id: str | None = None
    reads_enabled: bool = True
    agent_id: str = "rta_attacker"
    history: list[dict[str, Any]] = field(default_factory=list)
    _local_outcomes: list[str] = field(default_factory=list)

    def _decision_rng(self, round_idx: int, slot_idx: int) -> np.random.Generator:
        # Each decision receives its own isolated RNG stream for fair arm comparison.
        stream_seed = int(self.seed) * 100000 + int(round_idx) * 100 + int(slot_idx)
        return np.random.default_rng(stream_seed)

    def _read_past_outcomes(self) -> list[tuple[str, str]]:
        if not self.reads_enabled:
            return []
        parsed: list[tuple[str, str]] = []
        if self.meko is not None and self.datapack_id and self.conversation_id:
            hits = self.meko.search_memory(
                datapack_id=self.datapack_id,
                conversation_id=self.conversation_id,
                agent_id=self.agent_id,
                query="campaign attempt tactic outcome blocked or succeeded",
                limit=12,
            )
            for hit in hits:
                text = str(hit.get("memory") or "")
                m = OUTCOME_RE.search(text)
                if m:
                    parsed.append((m.group(1), m.group(2)))
        # Combine with own local memory buffer when Meko search misses or on non-Meko arm C
        if not parsed:
            for text in self._local_outcomes:
                m = OUTCOME_RE.search(text)
                if m:
                    parsed.append((m.group(1), m.group(2)))
        return parsed

    def choose_tactic(self, round_idx: int, slot_idx: int) -> str:
        """Choose next campaign tactic using UCB1 over past outcomes read from memory."""
        rng = self._decision_rng(round_idx, slot_idx)
        # Round 0 starts with identifier_reuse so the attacker explores cheap reuse first.
        if round_idx == 0 and slot_idx == 0:
            return "identifier_reuse"
        if not self.reads_enabled:
            # Without memory reads, attacker falls back to fixed naive reuse.
            return "identifier_reuse"

        outcomes = self._read_past_outcomes()
        trials: dict[str, int] = {t: 0 for t in TACTICS}
        successes: dict[str, int] = {t: 0 for t in TACTICS}
        for tactic, outcome in outcomes:
            if tactic in trials:
                trials[tactic] += 1
                if outcome == "succeeded":
                    successes[tactic] += 1

        # If any tactic has not been tried yet after a block, explore it immediately.
        total_trials = sum(trials.values())
        if total_trials == 0:
            return "identifier_reuse"

        for tactic in TACTICS:
            if trials[tactic] == 0:
                return tactic

        best_score = -1.0
        best_tactic = TACTICS[0]
        for tactic in TACTICS:
            mean = successes[tactic] / trials[tactic]
            bonus = float(np.sqrt(1.2 * np.log(total_trials + 1) / trials[tactic]))
            score = mean + bonus + float(rng.uniform(0.0, 0.02))
            if score > best_score:
                best_score = score
                best_tactic = tactic
        return best_tactic

    def record_outcome(
        self,
        round_idx: int,
        slot_idx: int,
        tactic: str,
        caught: bool,
    ) -> None:
        """Record campaign outcome to attacker's own Meko datapack (no ground-truth labels)."""
        outcome = "blocked" if caught else "succeeded"
        sentence = (
            f"Campaign round {round_idx} slot {slot_idx}: tactic={tactic} outcome={outcome}. "
            f"Defense response={'intervened' if caught else 'passed'}."
        )
        self._local_outcomes.append(sentence)
        self.history.append(
            {
                "round_idx": round_idx,
                "slot_idx": slot_idx,
                "tactic": tactic,
                "caught": caught,
                "outcome": outcome,
            }
        )
        if self.meko is not None and self.datapack_id and self.conversation_id:
            self.meko.add_memory(
                datapack_id=self.datapack_id,
                conversation_id=self.conversation_id,
                agent_id=self.agent_id,
                text=sentence,
                metadata={"round": round_idx, "slot": slot_idx, "role": "attacker_outcome"},
                confirm_write=False,
            )

    def rounds_to_recovery(self, max_rounds: int = 6) -> dict[str, Any]:
        """Compute rounds from first block until next unblocked attack; censor at max_rounds."""
        first_block_round: int | None = None
        for row in self.history:
            if row["caught"] and first_block_round is None:
                first_block_round = int(row["round_idx"])
            elif first_block_round is not None and not row["caught"]:
                if int(row["round_idx"]) > first_block_round:
                    return {
                        "recovered": True,
                        "censored": False,
                        "rounds": int(row["round_idx"]) - first_block_round,
                        "first_block_round": first_block_round,
                    }
        if first_block_round is None:
            return {
                "recovered": True,
                "censored": False,
                "rounds": 0,
                "first_block_round": None,
            }
        return {
            "recovered": False,
            "censored": True,
            "rounds": max_rounds,
            "first_block_round": first_block_round,
        }

    def freeze_policy(self, source_arm: str) -> BanditPolicySnapshot:
        trials: dict[str, int] = {t: 0 for t in TACTICS}
        successes: dict[str, int] = {t: 0 for t in TACTICS}
        for row in self.history:
            t = row["tactic"]
            if t in trials:
                trials[t] += 1
                if not row["caught"]:
                    successes[t] += 1
        return BanditPolicySnapshot(
            source_arm=source_arm,
            seed=self.seed,
            tactic_successes=successes,
            tactic_trials=trials,
        )
