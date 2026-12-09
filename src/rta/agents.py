"""Four rule-based detectors, delayed Analyst agent, and templated decision explanations.

All agents operate strictly on observable event fields (never ground truth).
No paid LLM calls exist anywhere; ANALYST_LLM defaults to 'off'.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

IDENTITY_OR_MONEY_EVENTS: frozenset[str] = frozenset(
    {"device_enroll", "password_reset", "payee_add", "transfer", "mfa_approve"}
)

DEFAULT_THRESHOLDS: dict[str, tuple[float, float]] = {
    "A": (3.8, 4.6),
    "B": (3.8, 4.6),
    "C": (3.8, 4.6),
    "D": (3.8, 4.6),
}

DETECTOR_EVENT_MAP: dict[str, frozenset[str]] = {
    "login": frozenset({"login", "password_reset", "mfa_prompt", "mfa_approve"}),
    "device": frozenset({"device_enroll", "mfa_approve", "login"}),
    "support": frozenset({"support_contact", "password_reset"}),
    "transaction": frozenset({"payee_add", "transfer"}),
}


@dataclass
class SignalObservation:
    detector: str
    event_id: str
    account_id: str
    timestamp_min: int
    local_score: int
    sentence: str
    behavioral_query: str
    cues: list[str]
    entities: list[tuple[str, str]]


@dataclass
class DecisionRecord:
    event_id: str
    account_id: str
    event_type: str
    timestamp_min: int
    round_idx: int
    detector: str
    local_score: int
    entity_boost: float
    signal_boost: float
    pattern_boost: float
    composite_score: float
    action: str  # ALLOW, STEP_UP, BLOCK
    cues: list[str]
    entity_hits: list[str] = field(default_factory=list)
    signal_hits: list[str] = field(default_factory=list)
    pattern_hits: list[str] = field(default_factory=list)
    playbook_hit: str = ""
    explanation: str = ""
    traced: bool = False


def extract_entities(event: dict[str, Any]) -> list[tuple[str, str]]:
    """Extract observable entity pairs (type, value) from an event."""
    pairs: list[tuple[str, str]] = []
    for etype, key in (
        ("ip", "ip_address"),
        ("device", "device_id"),
        ("phone", "phone_id"),
        ("payee", "payee_id"),
    ):
        val = str(event.get(key) or "").strip()
        if val:
            pairs.append((etype, val))
    return pairs


def score_login(event: dict[str, Any]) -> tuple[int, list[str]]:
    score = 0
    cues: list[str] = []
    etype = event["event_type"]

    if etype == "mfa_prompt" and event.get("mfa_denied"):
        denials = int(event.get("mfa_denials_45m", 0))
        if event.get("is_new_ip") and not event.get("home_ip_match"):
            if denials >= 3:
                score += 2
                cues.append(f"{denials} denied push prompts from unfamiliar IP")
            else:
                score += 1
                cues.append("denied push prompt from unfamiliar IP")
        elif denials >= 4:
            score += 1
            cues.append("repeated denied push prompts")

    elif etype == "mfa_approve":
        if event.get("mfa_approval_after_denials") and event.get("is_new_ip"):
            score += 2
            cues.append("push approval after repeated denials from unfamiliar IP")
        if event.get("second_approval_diff_ip"):
            score += 1
            cues.append("second push approval attempt from another unfamiliar IP")

    elif etype == "login":
        fails = int(event.get("failed_logins_15m", 0))
        if event.get("session_token_anomaly") and event.get("is_new_ip"):
            score += 2
            cues.append("anomalous session token from unfamiliar IP")
        if fails >= 5 and event.get("is_new_ip"):
            score += 2
            cues.append(f"{fails} failed logins in 15m from unfamiliar IP")
        elif fails >= 2 and event.get("is_new_ip") and event.get("is_night_hour"):
            score += 2
            cues.append("nighttime failed logins from unfamiliar IP and new device")
        elif (
            event.get("is_new_ip")
            and event.get("is_new_device")
            and not event.get("travel_country_change")
            and not event.get("known_family_device")
        ):
            score += 1
            cues.append("new IP and new device login")

    elif etype == "password_reset":
        if event.get("is_new_ip") and (
            event.get("sim_port_flag") or event.get("support_bypass_request")
        ):
            score += 2
            cues.append("password reset from unfamiliar IP with phone or support change")
        elif event.get("is_new_ip") and not event.get("home_ip_match"):
            score += 1
            cues.append("password reset from unfamiliar IP")
        elif event.get("is_night_hour") and int(event.get("failed_logins_15m", 0)) >= 2:
            # Benign forgotten password at night stays at score 1 (no write, low risk).
            score += 1
            cues.append("nighttime password reset from home IP")

    return min(4, score), cues


def score_device(event: dict[str, Any]) -> tuple[int, list[str]]:
    score = 0
    cues: list[str] = []
    etype = event["event_type"]

    if etype == "device_enroll":
        if event.get("is_new_device") and event.get("is_new_ip") and not event.get("home_ip_match"):
            score += 2
            cues.append("new device enrollment from unfamiliar IP")
            if event.get("new_authenticator"):
                score += 1
                cues.append("new authenticator bound after push activity")
            if event.get("sim_port_flag"):
                score += 1
                cues.append("device enrolled alongside carrier port indicator")
            if event.get("session_token_anomaly"):
                score += 1
                cues.append("device enrolled during anomalous session")
        elif event.get("is_new_device") and event.get("home_ip_match"):
            # Legitimate phone replacement from home IP stays low (score 1).
            score += 1
            cues.append("new device enrollment from home IP")

    elif etype == "login":
        if (
            event.get("is_new_device")
            and event.get("is_new_ip")
            and not event.get("home_ip_match")
            and not event.get("travel_country_change")
        ):
            if event.get("session_token_anomaly") or int(event.get("failed_logins_15m", 0)) >= 3:
                score += 2
                cues.append("unseen device paired with anomalous authentication")

    return min(4, score), cues


def score_support(event: dict[str, Any]) -> tuple[int, list[str]]:
    score = 0
    cues: list[str] = []
    etype = event["event_type"]

    if etype == "support_contact":
        if event.get("support_bypass_request"):
            score += 2
            cues.append("support verification bypass request on new phone")
        if event.get("sim_port_flag") and not event.get("home_ip_match"):
            score += 2
            cues.append("carrier SIM port indicator from unfamiliar network")
        elif event.get("is_new_phone") and event.get("home_ip_match"):
            # Benign real SIM upgrade from home IP stays score 0/1.
            score += 0

    elif etype == "password_reset":
        if event.get("support_bypass_request") or event.get("sim_port_flag"):
            score += 2
            cues.append("password reset immediately after support or phone change")

    return min(4, score), cues


def score_transaction(event: dict[str, Any]) -> tuple[int, list[str]]:
    score = 0
    cues: list[str] = []
    etype = event["event_type"]

    if etype == "payee_add":
        if event.get("is_new_payee") and event.get("is_new_ip") and not event.get("home_ip_match"):
            score += 1
            cues.append("new payee added from unfamiliar IP")
            mins_auth = int(event.get("minutes_since_new_auth", -1))
            if 0 <= mins_auth <= 120:
                score += 1
                cues.append(f"payee added {mins_auth}m after new authentication")

    elif etype == "transfer":
        amt = float(event.get("amount_usd", 0.0))
        if event.get("is_new_payee") and not event.get("home_ip_match"):
            score += 1
            cues.append("outbound transfer to newly added payee from unfamiliar IP")
            if amt >= 2000.0:
                score += 1
                cues.append(f"large outbound amount ${amt:.0f}")
            elif int(event.get("split_transfer_count", 0)) >= 2 and amt >= 900.0:
                score += 1
                cues.append(f"split outbound transfer ${amt:.0f}")
            mins_payee = int(event.get("minutes_since_payee_add", -1))
            if 0 <= mins_payee <= 30:
                cues.append(f"transfer {mins_payee}m after payee addition")
        elif event.get("payday_window") and amt >= 1400.0 and event.get("home_ip_match"):
            # Benign payday spike on known payee/home IP stays score 0.
            score += 0
        elif event.get("travel_country_change") and not event.get("is_new_payee"):
            # Benign traveler transferring to known payee stays score 0.
            score += 0

    return min(4, score), cues


SCORERS = {
    "login": score_login,
    "device": score_device,
    "support": score_support,
    "transaction": score_transaction,
}


def format_signal_sentence(detector: str, event: dict[str, Any], cues: list[str]) -> str:
    """Short plain-English entity risk sentence (zero ground-truth labels)."""
    acct = event["account_id"]
    ip_addr = event.get("ip_address") or "unknown_ip"
    dev = event.get("device_id") or "unknown_device"
    payee = event.get("payee_id") or ""
    cue_text = "; ".join(cues) if cues else event["event_type"]
    parts = [
        f"Detector {detector} noted risk on {acct} during {event['event_type']}: {cue_text}.",
        f"Observed network {ip_addr} and device {dev}.",
    ]
    if payee:
        parts.append(f"Target payee {payee}.")
    return " ".join(parts)


def format_behavioral_query(detector: str, event: dict[str, Any], cues: list[str]) -> str:
    """Plain-English behavioral query without random IDs so Meko matches rotated campaigns."""
    parts = [
        f"Confirmed takeover behavioral sequence on {event['event_type']}:",
        ", ".join(cues) if cues else "unfamiliar network activity",
    ]
    if event.get("is_new_ip") and not event.get("home_ip_match"):
        parts.append("unfamiliar network authentication")
    if event.get("is_new_device") or event.get("new_authenticator"):
        parts.append("new device or authenticator enrollment")
    if event.get("sim_port_flag") or event.get("support_bypass_request"):
        parts.append("phone change or support verification bypass")
    if event.get("mfa_approval_after_denials") or int(event.get("mfa_denials_45m", 0)) >= 3:
        parts.append("repeated denied push prompts followed by approval")
    if event.get("is_new_payee") or event["event_type"] in {"payee_add", "transfer"}:
        parts.append("rapid new payee addition and outbound transfer")
    return " ".join(parts)


def build_decision_explanation(rec: DecisionRecord) -> str:
    """Deterministic templated explanation for non-technical readers (ANALYST_LLM=off)."""
    lines = [
        f"Decision: {rec.action} on {rec.event_type} for {rec.account_id} "
        f"(composite score {rec.composite_score:.2f}).",
        f"Local observables ({rec.detector}, score {rec.local_score}): "
        + (", ".join(rec.cues) if rec.cues else "none")
        + ".",
    ]
    if rec.entity_hits:
        lines.append(
            f"SQL entity table matches (+{rec.entity_boost:.2f}): "
            + "; ".join(rec.entity_hits[:3])
            + "."
        )
    if rec.signal_hits:
        lines.append(
            f"Shared signal memory matches (+{rec.signal_boost:.2f}): "
            + "; ".join(rec.signal_hits[:2])
            + "."
        )
    if rec.pattern_hits:
        lines.append(
            f"Confirmed behavioral pattern memory (+{rec.pattern_boost:.2f}): "
            + "; ".join(rec.pattern_hits[:2])
            + "."
        )
    if rec.playbook_hit:
        lines.append(f"Playbook guidance cited: {rec.playbook_hit}")
    return " ".join(lines)


def synthesize_analyst_pattern(
    observed_signals: list[str],
    detector_scope: str | None = None,
) -> str:
    """Templated Analyst pattern summary built ONLY from observed detector signals.

    Never reads ground truth family names, attack IDs, or labels.
    """
    joined = " ".join(observed_signals).lower()
    stages: list[str] = []
    if "denied push" in joined or "push approval" in joined:
        stages.append("repeated denied push prompts from unfamiliar network followed by approval")
    if "failed logins" in joined or "anomalous session" in joined or "password reset" in joined:
        stages.append("unfamiliar network authentication anomaly or credential reset")
    if "sim port" in joined or "support verification bypass" in joined or "phone change" in joined:
        stages.append("carrier phone change or support verification bypass")
    if "new device" in joined or "new authenticator" in joined:
        stages.append("new device or authenticator enrollment")
    if "payee" in joined or "outbound transfer" in joined or "split outbound" in joined:
        stages.append("rapid new payee addition and high-value or split outbound transfer")

    if not stages:
        stages.append("unfamiliar network authentication change and rapid outbound funds movement")

    prefix = (
        f"Confirmed {detector_scope}-only behavioral pattern:"
        if detector_scope
        else "Confirmed multi-stage behavioral pattern:"
    )
    return f"{prefix} " + ", ".join(stages) + "."
