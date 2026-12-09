"""Four defense arms (A, B, C, D) running identical rule detectors over different memory backends."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rta.agents import (
    DEFAULT_THRESHOLDS,
    DETECTOR_EVENT_MAP,
    IDENTITY_OR_MONEY_EVENTS,
    SCORERS,
    DecisionRecord,
    build_decision_explanation,
    extract_entities,
    format_behavioral_query,
    format_signal_sentence,
    synthesize_analyst_pattern,
)
from rta.entity_store import EntityStore, SQLiteEntityStore
from rta.meko_client import MekoClient

ARM_LABELS: dict[str, str] = {
    "A": "A (shared Meko)",
    "B": "B (isolated Meko)",
    "C": "C (table only SQLite)",
    "D": "D (local Postgres stand-in)",
}

# DEFAULT_THRESHOLDS is imported from rta.agents so pure-Python scripts share one source of truth.
__all__ = ["ARM_LABELS", "DEFAULT_THRESHOLDS", "ArmRunResult", "DefenseArm"]


@dataclass
class ArmRunResult:
    arm: str
    arm_label: str
    seed: int
    decisions: list[DecisionRecord]
    traced_decisions: list[DecisionRecord]
    promoted_pattern_count: int
    playbook_uploads: int
    selflearning_status: dict[str, Any] = field(default_factory=dict)
    artifact_meta: dict[str, Any] = field(default_factory=dict)


class DefenseArm:
    """Executes the four detectors + delayed Analyst for one of arms A, B, C, or D."""

    def __init__(
        self,
        arm: str,
        run_id: str,
        meko: MekoClient | None = None,
        entity_store: EntityStore | None = None,
        playbooks_dir: Path | None = None,
        step_up_threshold: float | None = None,
        block_threshold: float | None = None,
        active_detectors: set[str] | None = None,
        upload_playbooks: bool = True,
        simulated_retrieval_miss_rate: float = 0.0,
        require_empty_datapacks: bool = True,
        meko_exact_id_boost: float = 2.0,
    ) -> None:
        if arm not in ARM_LABELS:
            raise ValueError(f"Unknown arm: {arm}")
        if not (0.0 <= float(simulated_retrieval_miss_rate) <= 1.0):
            raise ValueError("simulated_retrieval_miss_rate must be in [0.0, 1.0]")
        self.arm = arm
        self.simulated_retrieval_miss_rate = float(simulated_retrieval_miss_rate)
        self.require_empty_datapacks = bool(require_empty_datapacks)
        self.meko_exact_id_boost = float(meko_exact_id_boost)
        self.arm_label = (
            f"{ARM_LABELS[arm]} (sim miss {self.simulated_retrieval_miss_rate:.2f})"
            if self.simulated_retrieval_miss_rate > 0.0
            else ARM_LABELS[arm]
        )
        self.run_id = run_id
        self.meko = meko
        self.entity_store = entity_store
        self.playbooks_dir = playbooks_dir
        self.active_detectors = active_detectors or set(DETECTOR_EVENT_MAP.keys())

        default_su, default_bl = DEFAULT_THRESHOLDS[arm]
        self.step_up_threshold = default_su if step_up_threshold is None else float(step_up_threshold)
        self.block_threshold = default_bl if block_threshold is None else float(block_threshold)

        self.signals_dp: str | None = None
        self.patterns_dp: str | None = None
        self.isolated_dps: dict[str, str] = {}
        self._conversations: dict[tuple[str, str], str] = {}
        self.playbook_uploads = 0
        self.promoted_pattern_count = 0

        # Track per-account observed detector signals in memory so Analyst can inspect
        # detector-scoped evidence without ever reading ground-truth labels.
        self._account_signals: dict[str, list[dict[str, Any]]] = {}
        self._confirmed_count = 0

        if arm == "C" and self.entity_store is None:
            self.entity_store = SQLiteEntityStore(":memory:")
        if arm in {"A", "B", "D"} and self.meko is None:
            raise ValueError(f"Arm {arm} requires a MekoClient")
        if arm == "D" and self.entity_store is None:
            raise ValueError("Arm D requires a Postgres EntityStore (or explicit EntityStore)")

        self._setup_datapacks(upload_playbooks=upload_playbooks)

    def _conv(self, datapack_id: str, agent_id: str) -> str:
        assert self.meko is not None
        key = (datapack_id, agent_id)
        if key not in self._conversations:
            self._conversations[key] = self.meko.ensure_conversation(
                datapack_id=datapack_id,
                agent_id=agent_id,
                title=f"rta-{self.run_id}-{self.arm.lower()}-{agent_id}",
                session_id=f"rta-{self.run_id}-{self.arm.lower()}-{agent_id}",
            )
        return self._conversations[key]

    def _setup_datapacks(self, upload_playbooks: bool) -> None:
        if self.entity_store is not None:
            self.entity_store.reset()
        if self.meko is None:
            return

        arm_slug = self.arm.lower()
        if self.arm in {"A", "D"}:
            if self.arm == "A":
                sig_name = f"rta-{self.run_id}-{arm_slug}-signals"
                self.signals_dp = self.meko.ensure_datapack(sig_name)
                if self.require_empty_datapacks:
                    self.meko.assert_datapack_empty(self.signals_dp, name=sig_name)
            pat_name = f"rta-{self.run_id}-{arm_slug}-patterns"
            self.patterns_dp = self.meko.ensure_datapack(pat_name)
            if self.require_empty_datapacks:
                self.meko.assert_datapack_empty(self.patterns_dp, name=pat_name)
            if upload_playbooks and self.playbooks_dir and self.playbooks_dir.is_dir():
                cid = self._conv(self.patterns_dp, "rta_analyst")
                for md_file in sorted(self.playbooks_dir.glob("*.md")):
                    self.meko.upload_kb_file(
                        datapack_id=self.patterns_dp,
                        conversation_id=cid,
                        file_path=md_file,
                        agent_id="rta_analyst",
                    )
                    self.playbook_uploads += 1

        elif self.arm == "B":
            for det in sorted(DETECTOR_EVENT_MAP.keys()):
                iso_name = f"rta-{self.run_id}-{arm_slug}-iso-{det}"
                dp_id = self.meko.ensure_datapack(iso_name)
                if self.require_empty_datapacks:
                    self.meko.assert_datapack_empty(dp_id, name=iso_name)
                self.isolated_dps[det] = dp_id

    def _is_simulated_search_miss(self, event_id: str, channel: str) -> bool:
        """Deterministic all-search retrieval-miss stress for Arm A sensitivity rows."""
        if self.arm != "A" or self.simulated_retrieval_miss_rate <= 0.0:
            return False
        miss_pct = int(round(self.simulated_retrieval_miss_rate * 100))
        hval = int(hashlib.sha256(f"{event_id}:{channel}".encode()).hexdigest()[:8], 16)
        return (hval % 100) < miss_pct

    def _query_signals_and_patterns(
        self,
        detector: str,
        event: dict[str, Any],
        cues: list[str],
    ) -> tuple[float, list[str], float, list[str], float, list[str]]:
        """Query SQL entity store and/or Meko according to arm rules."""
        acct = event["account_id"]
        entities = extract_entities(event)
        entity_boost = 0.0
        entity_hits: list[str] = []
        signal_boost = 0.0
        signal_hits: list[str] = []
        pattern_boost = 0.0
        pattern_hits: list[str] = []

        # 1. Exact SQL EntityStore joins (Arms C and D)
        if self.entity_store is not None:
            since = max(0, int(event["timestamp_min"]) - 180)
            lookup = self.entity_store.lookup_entity_signals(acct, entities, since_min=since)
            if lookup["confirmed_bad_entities"]:
                entity_boost += 3.5
                for row in lookup["confirmed_bad_entities"][:3]:
                    item = f"confirmed bad {row['entity_type']}={row['entity_value']}"
                    if item not in entity_hits:
                        entity_hits.append(item)
            if lookup["linked_entity_signals"]:
                entity_boost += 1.0
                for row in lookup["linked_entity_signals"][:2]:
                    item = f"shared {row['entity_type']}={row['entity_value']} seen on {row['account_id']}"
                    if item not in entity_hits:
                        entity_hits.append(item)
            other_dets = {
                row["detector"]
                for row in lookup["account_signals"]
                if row["detector"] != detector
            }
            if other_dets:
                entity_boost += min(1.4, 0.7 * len(other_dets))
                entity_hits.append(
                    f"prior account signals from {', '.join(sorted(other_dets))}"
                )

        # 2. Meko signal search (Arm A shared, Arm B isolated detector-only)
        if self.meko is not None and self.arm == "A" and self.signals_dp:
            cid = self._conv(self.signals_dp, f"rta_{detector}")
            sig_query = (
                f"Risk signals for {acct} or {event.get('ip_address', '')} "
                f"{event.get('device_id', '')}: {' '.join(cues)}"
            )
            hits = self.meko.search_memory(
                datapack_id=self.signals_dp,
                conversation_id=cid,
                agent_id=f"rta_{detector}",
                query=sig_query,
                limit=5,
            )
            if self._is_simulated_search_miss(str(event["event_id"]), f"signals:{detector}"):
                hits = []
            matched_other = 0
            matched_entity = False
            for h in hits:
                mem_text = str(h.get("memory") or "")
                score = float(h.get("score") or 0.0)
                if score < 0.22:
                    continue
                if acct in mem_text:
                    if f"Detector {detector} " not in mem_text:
                        matched_other += 1
                        if mem_text[:120] not in signal_hits:
                            signal_hits.append(mem_text[:120])
                elif any(val and val in mem_text for _, val in entities):
                    # Cross-account exact-ID match via Meko text search (lower recall than SQL)
                    matched_entity = True
                    if mem_text[:120] not in signal_hits:
                        signal_hits.append(mem_text[:120])
            if matched_other > 0:
                signal_boost += min(1.4, 0.7 * matched_other)
            if matched_entity:
                signal_boost += self.meko_exact_id_boost

        elif self.meko is not None and self.arm == "B":
            iso_dp = self.isolated_dps[detector]
            cid = self._conv(iso_dp, f"rta_{detector}")
            hits = self.meko.search_memory(
                datapack_id=iso_dp,
                conversation_id=cid,
                agent_id=f"rta_{detector}",
                query=format_behavioral_query(detector, event, cues),
                limit=4,
            )
            for h in hits:
                mem_text = str(h.get("memory") or "")
                score = float(h.get("score") or 0.0)
                if score >= 0.35 and f"{detector}-only behavioral pattern" in mem_text.lower():
                    pattern_boost = max(pattern_boost, 0.8)
                    pattern_hits.append(mem_text[:120])

        # 3. Meko shared confirmed behavioral patterns (Arms A and D)
        if self.meko is not None and self.arm in {"A", "D"} and self.patterns_dp:
            # Gate pattern boost on unfamiliar multi-stage cues (not travel) + structural verification.
            has_unfamiliar_chain = (
                bool(event.get("is_new_ip"))
                and not bool(event.get("home_ip_match"))
                and not bool(event.get("travel_country_change"))
                and (
                    bool(event.get("is_new_payee"))
                    or bool(event.get("new_authenticator"))
                    or bool(event.get("mfa_approval_after_denials"))
                    or bool(event.get("sim_port_flag"))
                    or bool(event.get("support_bypass_request"))
                    or bool(event.get("session_token_anomaly"))
                )
            )
            if has_unfamiliar_chain:
                cid = self._conv(self.patterns_dp, f"rta_{detector}")
                beh_query = format_behavioral_query(detector, event, cues)
                hits = self.meko.search_memory(
                    datapack_id=self.patterns_dp,
                    conversation_id=cid,
                    agent_id=f"rta_{detector}",
                    query=beh_query,
                    limit=4,
                )
                if self._is_simulated_search_miss(str(event["event_id"]), f"patterns:{detector}"):
                    hits = []
                for h in hits:
                    mem_text = str(h.get("memory") or "")
                    score = float(h.get("score") or 0.0)
                    # Combine semantic similarity with structural cue verification.
                    if score >= 0.25 and "confirmed multi-stage behavioral pattern" in mem_text.lower():
                        pattern_boost = max(pattern_boost, 2.2)
                        snippet = mem_text[:140]
                        if snippet not in pattern_hits:
                            pattern_hits.append(snippet)

        return entity_boost, entity_hits, signal_boost, signal_hits, pattern_boost, pattern_hits

    def process_event(self, event: dict[str, Any]) -> list[DecisionRecord]:
        """Process one observable event through matching active detectors."""
        etype = event["event_type"]
        acct = event["account_id"]
        entities = extract_entities(event)
        records: list[DecisionRecord] = []

        for detector, handled_types in DETECTOR_EVENT_MAP.items():
            if detector not in self.active_detectors or etype not in handled_types:
                continue

            local_score, cues = SCORERS[detector](event)
            sentence = ""

            # Rule: write short plain-English entity sentences ONLY at local score >= 2.
            if local_score >= 2:
                sentence = format_signal_sentence(detector, event, cues)
                self._account_signals.setdefault(acct, []).append(
                    {
                        "detector": detector,
                        "event_id": event["event_id"],
                        "timestamp_min": event["timestamp_min"],
                        "sentence": sentence,
                    }
                )
                if self.entity_store is not None:
                    for etype_name, eval_str in entities:
                        self.entity_store.add_signal(
                            account_id=acct,
                            entity_type=etype_name,
                            entity_value=eval_str,
                            detector=detector,
                            risk_score=local_score,
                            summary=sentence,
                            event_id=event["event_id"],
                            timestamp_min=event["timestamp_min"],
                        )
                if self.meko is not None:
                    if self.arm == "A" and self.signals_dp:
                        cid = self._conv(self.signals_dp, f"rta_{detector}")
                        self.meko.add_memory(
                            datapack_id=self.signals_dp,
                            conversation_id=cid,
                            agent_id=f"rta_{detector}",
                            text=sentence,
                            metadata={"detector": detector, "event_type": etype},
                            confirm_write=False,
                        )
                    elif self.arm == "B":
                        iso_dp = self.isolated_dps[detector]
                        cid = self._conv(iso_dp, f"rta_{detector}")
                        self.meko.add_memory(
                            datapack_id=iso_dp,
                            conversation_id=cid,
                            agent_id=f"rta_{detector}",
                            text=sentence,
                            metadata={"detector": detector, "event_type": etype},
                            confirm_write=False,
                        )

            # Rule: read signals and patterns ONLY on identity/money events at local score >= 1 (gated).
            entity_boost = 0.0
            entity_hits: list[str] = []
            signal_boost = 0.0
            signal_hits: list[str] = []
            pattern_boost = 0.0
            pattern_hits: list[str] = []

            if etype in IDENTITY_OR_MONEY_EVENTS and local_score >= 1:
                (
                    entity_boost,
                    entity_hits,
                    signal_boost,
                    signal_hits,
                    pattern_boost,
                    pattern_hits,
                ) = self._query_signals_and_patterns(detector, event, cues)

            composite = round(float(local_score) + entity_boost + signal_boost + pattern_boost, 3)
            if composite >= self.block_threshold:
                action = "BLOCK"
            elif composite >= self.step_up_threshold:
                action = "STEP_UP"
            else:
                action = "ALLOW"

            playbook_hit = ""
            rec = DecisionRecord(
                event_id=event["event_id"],
                account_id=acct,
                event_type=etype,
                timestamp_min=int(event["timestamp_min"]),
                round_idx=int(event.get("round_idx", 0)),
                detector=detector,
                local_score=local_score,
                entity_boost=entity_boost,
                signal_boost=signal_boost,
                pattern_boost=pattern_boost,
                composite_score=composite,
                action=action,
                cues=list(cues),
                entity_hits=entity_hits,
                signal_hits=signal_hits,
                pattern_hits=pattern_hits,
            )

            # Rule: trace every STEP_UP and BLOCK turn; search KB playbooks on BLOCK.
            # ALLOW decisions are never traced (saves quota).
            if action in {"STEP_UP", "BLOCK"}:
                if action == "BLOCK" and self.meko is not None and self.patterns_dp:
                    cid_kb = self._conv(self.patterns_dp, f"rta_{detector}")
                    kb_hits = self.meko.search_kb(
                        datapack_id=self.patterns_dp,
                        conversation_id=cid_kb,
                        agent_id=f"rta_{detector}",
                        query=f"mandatory block actions for {etype} {' '.join(cues)}",
                        limit=2,
                    )
                    if kb_hits:
                        playbook_hit = str(kb_hits[0].get("chunk_text") or "")[:180].replace("\n", " ")
                        rec.playbook_hit = playbook_hit

                rec.explanation = build_decision_explanation(rec)

                trace_dp = self.patterns_dp if self.arm in {"A", "D"} else self.isolated_dps.get(detector)
                if self.meko is not None and trace_dp:
                    cid_tr = self._conv(trace_dp, f"rta_{detector}")
                    self.meko.add_decision_turn(
                        datapack_id=trace_dp,
                        conversation_id=cid_tr,
                        agent_id=f"rta_{detector}",
                        input_text=f"Event {event['event_id']} ({etype}) on {acct}",
                        output_text=f"{action} (score={composite:.2f})",
                        reasoning=rec.explanation,
                        plan=[
                            f"Apply {action} policy on {acct}.",
                            "Retain entity and behavioral memory trace for delayed Analyst review.",
                        ],
                        metadata={"event_id": event["event_id"], "action": action, "arm": self.arm},
                    )
                    rec.traced = True

            records.append(rec)

        return records

    def confirm_incident_delayed(
        self,
        account_id: str,
        entities_used: list[tuple[str, str]],
        confirmed_at_min: int,
    ) -> None:
        """Delayed Analyst confirmation: reads via context_search, writes pattern, promotes to Collective Memory.

        Receives ONLY account_id, observable entities, and timestamp (never family/attack_id/labels).
        """
        self._confirmed_count += 1
        incident_ref = f"conf_{self._confirmed_count:04d}"

        if self.entity_store is not None:
            self.entity_store.mark_confirmed_entities(
                entities=entities_used,
                incident_ref=incident_ref,
                timestamp_min=confirmed_at_min,
            )

        acct_sigs = self._account_signals.get(account_id, [])
        observed_texts = [s["sentence"] for s in acct_sigs]

        if self.meko is None:
            return

        if self.arm in {"A", "D"} and self.patterns_dp:
            # Analyst reads everything via context_search
            search_dp = self.signals_dp if (self.arm == "A" and self.signals_dp) else self.patterns_dp
            cid_search = self._conv(search_dp, "rta_analyst")
            ctx = self.meko.context_search(
                datapack_id=search_dp,
                conversation_id=cid_search,
                agent_id="rta_analyst",
                query=f"risk signals for {account_id}",
                limit=6,
            )
            for item in (ctx.get("results", {}).get("memory") or []):
                txt = str(item.get("memory") or "")
                if txt and txt not in observed_texts:
                    observed_texts.append(txt)

            pattern_text = synthesize_analyst_pattern(observed_texts, detector_scope=None)
            cid_pat = self._conv(self.patterns_dp, "rta_analyst")
            # Add learning and promote it to Collective Memory (verified by memory_get_by_id).
            promo_add = self.meko.add_memory(
                datapack_id=self.patterns_dp,
                conversation_id=cid_pat,
                agent_id="rta_analyst",
                text=pattern_text,
                metadata={"role": "confirmed_pattern", "incident_ref": incident_ref},
                confirm_write=True,
            )
            results = promo_add.get("results") or []
            if results and results[0].get("id"):
                self.meko.promote_memory(
                    datapack_id=self.patterns_dp,
                    conversation_id=cid_pat,
                    agent_id="rta_analyst",
                    memory_ids=[str(results[0]["id"])],
                )
                self.promoted_pattern_count += 1
            # Keep an active searchable copy in patterns memory for detector memory_search reads.
            self.meko.add_memory(
                datapack_id=self.patterns_dp,
                conversation_id=cid_pat,
                agent_id="rta_analyst",
                text=pattern_text,
                metadata={"role": "active_pattern_index", "incident_ref": incident_ref},
                confirm_write=False,
            )

        elif self.arm == "B":
            # Isolated arm: Analyst writes 4 separate detector-scoped patterns (4 adds per incident),
            # each restricted strictly to what that detector saw.
            for det in sorted(DETECTOR_EVENT_MAP.keys()):
                det_dp = self.isolated_dps[det]
                det_texts = [s["sentence"] for s in acct_sigs if s["detector"] == det]
                scoped_pattern = synthesize_analyst_pattern(det_texts, detector_scope=det)
                cid = self._conv(det_dp, "rta_analyst")
                self.meko.add_memory(
                    datapack_id=det_dp,
                    conversation_id=cid,
                    agent_id="rta_analyst",
                    text=scoped_pattern,
                    metadata={"role": "isolated_pattern", "detector": det, "incident_ref": incident_ref},
                    confirm_write=False,
                )

    def finalize_world(
        self,
        seed: int,
        decisions: list[DecisionRecord],
        report_markdown: str | None = None,
    ) -> ArmRunResult:
        traced = [d for d in decisions if d.traced]
        sl_status: dict[str, Any] = {}
        art_meta: dict[str, Any] = {}
        if self.meko is not None and self.arm in {"A", "D"} and self.patterns_dp:
            cid = self._conv(self.patterns_dp, "rta_analyst")
            sl_status = self.meko.optional_selflearning_status(self.patterns_dp, cid)
            if report_markdown:
                art_meta = self.meko.put_artifact(
                    datapack_id=self.patterns_dp,
                    conversation_id=cid,
                    agent_id="rta_analyst",
                    filename=f"rta-{self.run_id}-arm{self.arm}-seed{seed}.md",
                    content_bytes=report_markdown.encode("utf-8"),
                    content_type="text/markdown",
                )
        return ArmRunResult(
            arm=self.arm,
            arm_label=self.arm_label,
            seed=seed,
            decisions=decisions,
            traced_decisions=traced,
            promoted_pattern_count=self.promoted_pattern_count,
            playbook_uploads=self.playbook_uploads,
            selflearning_status=sl_status,
            artifact_meta=art_meta,
        )
