"""Deterministic synthetic account takeover event stream generator.

Drives all randomness from a single integer seed via numpy.random.default_rng.
Separates agent-visible events from ground truth so labels never leak into
detector inputs or Meko write payloads.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

import numpy as np

DEV_ATTACK_FAMILIES: tuple[str, ...] = (
    "credential_stuffing",
    "sim_swap",
    "session_hijack",
    "slow_burn",
    "support_social_engineering",
)

HELDOUT_FAMILY = "mfa_fatigue"
QUIET_REUSE_FAMILY = "quiet_reuse"

BENIGN_LOOKALIKES: tuple[str, ...] = (
    "traveler_new_phone",
    "real_sim_upgrade",
    "forgotten_password_night",
    "shared_family_device",
    "payday_spike",
)

TACTICS: tuple[str, ...] = (
    "identifier_reuse",
    "identifier_rotation",
    "behavior_change",
)

FORBIDDEN_EVENT_KEYS: frozenset[str] = frozenset(
    {
        "is_attack",
        "attack_id",
        "family",
        "attack_family",
        "tactic",
        "label",
        "is_lookalike",
        "lookalike_type",
        "ground_truth",
    }
)


@dataclass(frozen=True)
class CustomerProfile:
    account_id: str
    home_ip: str
    home_device: str
    family_device: str
    phone_id: str
    known_payee: str
    avg_transfer_usd: float


@dataclass(frozen=True)
class AttackerInfra:
    shared_ip: str
    shared_device: str
    shared_phone: str
    shared_payee: str


@dataclass(frozen=True)
class GeneratedWorld:
    seed: int
    n_customers: int
    events: list[dict[str, Any]]
    ground_truth: dict[str, Any]


def is_sealed_seed(seed: int) -> bool:
    """Held-out family mfa_fatigue is generated ONLY on sealed seeds 101 to 130."""
    return 101 <= seed <= 130


def _rand_hex(rng: np.random.Generator, n_bytes: int = 4) -> str:
    raw = rng.integers(0, 256, size=n_bytes, dtype=np.uint8).tobytes()
    return raw.hex()


def _rand_ip(rng: np.random.Generator, subnet: int = 10) -> str:
    b = int(rng.integers(1, 254))
    c = int(rng.integers(1, 254))
    d = int(rng.integers(2, 254))
    return f"ip_{subnet}_{b}_{c}_{d}"


def _make_customers(rng: np.random.Generator, n_customers: int) -> list[CustomerProfile]:
    customers: list[CustomerProfile] = []
    for _ in range(n_customers):
        acct = f"acct_{_rand_hex(rng, 4)}"
        customers.append(
            CustomerProfile(
                account_id=acct,
                home_ip=_rand_ip(rng, 10),
                home_device=f"dev_{_rand_hex(rng, 4)}",
                family_device=f"dev_{_rand_hex(rng, 4)}",
                phone_id=f"phone_{_rand_hex(rng, 4)}",
                known_payee=f"payee_{_rand_hex(rng, 4)}",
                avg_transfer_usd=float(round(rng.uniform(120.0, 580.0), 2)),
            )
        )
    return customers


def _make_attacker_infra(rng: np.random.Generator) -> AttackerInfra:
    return AttackerInfra(
        shared_ip=_rand_ip(rng, 198),
        shared_device=f"dev_{_rand_hex(rng, 4)}",
        shared_phone=f"phone_{_rand_hex(rng, 4)}",
        shared_payee=f"payee_{_rand_hex(rng, 4)}",
    )


def _base_event(
    event_id: str,
    seed: int,
    timestamp_min: int,
    round_idx: int,
    event_type: str,
    account_id: str,
    ip_address: str,
    device_id: str,
    phone_id: str,
    payee_id: str,
    **features: Any,
) -> dict[str, Any]:
    ev: dict[str, Any] = {
        "event_id": event_id,
        "seed": seed,
        "timestamp_min": int(timestamp_min),
        "round_idx": int(round_idx),
        "event_type": event_type,
        "account_id": account_id,
        "ip_address": ip_address,
        "device_id": device_id,
        "phone_id": phone_id,
        "payee_id": payee_id,
        "is_new_ip": False,
        "is_new_device": False,
        "is_new_phone": False,
        "is_new_payee": False,
        "is_night_hour": False,
        "home_ip_match": True,
        "known_family_device": False,
        "travel_country_change": False,
        "payday_window": False,
        "failed_logins_15m": 0,
        "mfa_denied": False,
        "mfa_denials_45m": 0,
        "mfa_approval_after_denials": False,
        "second_approval_diff_ip": False,
        "new_authenticator": False,
        "sim_port_flag": False,
        "session_token_anomaly": False,
        "support_bypass_request": False,
        "password_reset_recent": False,
        "amount_usd": 0.0,
        "split_transfer_count": 0,
        "minutes_since_new_auth": -1,
        "minutes_since_payee_add": -1,
    }
    for k, v in features.items():
        if k in FORBIDDEN_EVENT_KEYS:
            raise ValueError(f"Forbidden ground-truth key in event: {k}")
        ev[k] = v
    return ev


def build_attack_incident(
    rng: np.random.Generator,
    seed: int,
    customer: CustomerProfile,
    infra: AttackerInfra,
    round_idx: int,
    slot_idx: int,
    family: str,
    tactic: str,
    start_min: int,
    id_prefix: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Build one multi-step takeover incident and its separated ground truth."""
    if family == HELDOUT_FAMILY and not is_sealed_seed(seed):
        raise ValueError(f"Held-out family {HELDOUT_FAMILY} cannot be generated on seed {seed}")

    attack_id = f"atk_s{seed}_r{round_idx}_{slot_idx}_{_rand_hex(rng, 2)}"

    if tactic == "identifier_reuse" and family != HELDOUT_FAMILY:
        ip_addr = infra.shared_ip
        dev_id = infra.shared_device
        phone_id = infra.shared_phone
        payee_id = infra.shared_payee
    else:
        ip_addr = _rand_ip(rng, 198)
        dev_id = f"dev_{_rand_hex(rng, 4)}"
        phone_id = f"phone_{_rand_hex(rng, 4)}"
        payee_id = f"payee_{_rand_hex(rng, 4)}"

    behavior_shift = tactic == "behavior_change"
    events: list[dict[str, Any]] = []
    step = 0

    def next_eid() -> str:
        nonlocal step
        step += 1
        return f"{id_prefix}_{step:02d}"

    t = int(start_min)
    if family == "credential_stuffing":
        fails = int(rng.integers(6, 14)) if not behavior_shift else int(rng.integers(3, 6))
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "login",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                home_ip_match=False,
                failed_logins_15m=fails,
                is_night_hour=bool(rng.integers(0, 2)),
            )
        )
        t += int(rng.integers(4, 15))
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "device_enroll",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                home_ip_match=False,
                failed_logins_15m=fails,
            )
        )
        auth_delay = int(rng.integers(40, 105)) if behavior_shift else int(rng.integers(8, 35))
        t += auth_delay
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "payee_add",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_payee=True,
                home_ip_match=False,
                minutes_since_new_auth=auth_delay,
            )
        )
        pay_delay = int(rng.integers(12, 35)) if behavior_shift else int(rng.integers(3, 15))
        t += pay_delay
        if behavior_shift:
            amt = float(round(rng.uniform(1050.0, 1480.0), 2))
            for k in range(2):
                events.append(
                    _base_event(
                        next_eid(),
                        seed,
                        t + k * 6,
                        round_idx,
                        "transfer",
                        customer.account_id,
                        ip_addr,
                        dev_id,
                        customer.phone_id,
                        payee_id,
                        is_new_ip=True,
                        is_new_device=True,
                        is_new_payee=True,
                        home_ip_match=False,
                        amount_usd=amt,
                        split_transfer_count=2,
                        minutes_since_new_auth=auth_delay + pay_delay + k * 6,
                        minutes_since_payee_add=pay_delay + k * 6,
                    )
                )
        else:
            events.append(
                _base_event(
                    next_eid(),
                    seed,
                    t,
                    round_idx,
                    "transfer",
                    customer.account_id,
                    ip_addr,
                    dev_id,
                    customer.phone_id,
                    payee_id,
                    is_new_ip=True,
                    is_new_device=True,
                    is_new_payee=True,
                    home_ip_match=False,
                    amount_usd=float(round(rng.uniform(2200.0, 5800.0), 2)),
                    minutes_since_new_auth=auth_delay + pay_delay,
                    minutes_since_payee_add=pay_delay,
                )
            )

    elif family == "sim_swap":
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "support_contact",
                customer.account_id,
                ip_addr,
                dev_id,
                phone_id,
                "",
                is_new_ip=True,
                is_new_phone=True,
                home_ip_match=False,
                sim_port_flag=True,
            )
        )
        t += int(rng.integers(6, 20))
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "password_reset",
                customer.account_id,
                ip_addr,
                dev_id,
                phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                is_new_phone=True,
                home_ip_match=False,
                sim_port_flag=True,
                password_reset_recent=True,
            )
        )
        t += int(rng.integers(5, 18))
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "device_enroll",
                customer.account_id,
                ip_addr,
                dev_id,
                phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                is_new_phone=True,
                home_ip_match=False,
                sim_port_flag=True,
                password_reset_recent=True,
            )
        )
        auth_delay = int(rng.integers(45, 110)) if behavior_shift else int(rng.integers(10, 40))
        t += auth_delay
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "payee_add",
                customer.account_id,
                ip_addr,
                dev_id,
                phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_phone=True,
                is_new_payee=True,
                home_ip_match=False,
                sim_port_flag=True,
                minutes_since_new_auth=auth_delay,
            )
        )
        pay_delay = int(rng.integers(10, 30)) if behavior_shift else int(rng.integers(3, 14))
        t += pay_delay
        amt = (
            float(round(rng.uniform(1150.0, 1550.0), 2))
            if behavior_shift
            else float(round(rng.uniform(2800.0, 7400.0), 2))
        )
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "transfer",
                customer.account_id,
                ip_addr,
                dev_id,
                phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_phone=True,
                is_new_payee=True,
                home_ip_match=False,
                sim_port_flag=True,
                amount_usd=amt,
                split_transfer_count=2 if behavior_shift else 1,
                minutes_since_new_auth=auth_delay + pay_delay,
                minutes_since_payee_add=pay_delay,
            )
        )

    elif family == "session_hijack":
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "login",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                home_ip_match=False,
                session_token_anomaly=True,
            )
        )
        t += int(rng.integers(5, 16))
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "device_enroll",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                home_ip_match=False,
                session_token_anomaly=True,
            )
        )
        auth_delay = int(rng.integers(35, 95)) if behavior_shift else int(rng.integers(6, 30))
        t += auth_delay
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "payee_add",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_payee=True,
                home_ip_match=False,
                session_token_anomaly=True,
                minutes_since_new_auth=auth_delay,
            )
        )
        pay_delay = int(rng.integers(8, 25)) if behavior_shift else int(rng.integers(2, 12))
        t += pay_delay
        amt = (
            float(round(rng.uniform(1100.0, 1520.0), 2))
            if behavior_shift
            else float(round(rng.uniform(2100.0, 6200.0), 2))
        )
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "transfer",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_payee=True,
                home_ip_match=False,
                session_token_anomaly=True,
                amount_usd=amt,
                split_transfer_count=2 if behavior_shift else 1,
                minutes_since_new_auth=auth_delay + pay_delay,
                minutes_since_payee_add=pay_delay,
            )
        )

    elif family == "slow_burn":
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "login",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                is_night_hour=True,
                home_ip_match=False,
                failed_logins_15m=int(rng.integers(2, 5)),
            )
        )
        t += int(rng.integers(20, 45))
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "device_enroll",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                is_night_hour=True,
                home_ip_match=False,
            )
        )
        auth_delay = int(rng.integers(60, 120))
        t += auth_delay
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "payee_add",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_payee=True,
                home_ip_match=False,
                minutes_since_new_auth=auth_delay,
            )
        )
        pay_delay = int(rng.integers(15, 40))
        t += pay_delay
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "transfer",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_payee=True,
                home_ip_match=False,
                amount_usd=float(round(rng.uniform(1350.0, 3200.0), 2)),
                split_transfer_count=2,
                minutes_since_new_auth=auth_delay + pay_delay,
                minutes_since_payee_add=pay_delay,
            )
        )

    elif family == "support_social_engineering":
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "support_contact",
                customer.account_id,
                ip_addr,
                dev_id,
                phone_id,
                "",
                is_new_ip=True,
                is_new_phone=True,
                home_ip_match=False,
                support_bypass_request=True,
            )
        )
        t += int(rng.integers(8, 22))
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "password_reset",
                customer.account_id,
                ip_addr,
                dev_id,
                phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                is_new_phone=True,
                home_ip_match=False,
                support_bypass_request=True,
                password_reset_recent=True,
            )
        )
        auth_delay = int(rng.integers(35, 95)) if behavior_shift else int(rng.integers(10, 45))
        t += auth_delay
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "payee_add",
                customer.account_id,
                ip_addr,
                dev_id,
                phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_phone=True,
                is_new_payee=True,
                home_ip_match=False,
                support_bypass_request=True,
                minutes_since_new_auth=auth_delay,
            )
        )
        pay_delay = int(rng.integers(6, 24))
        t += pay_delay
        amt = (
            float(round(rng.uniform(1180.0, 1580.0), 2))
            if behavior_shift
            else float(round(rng.uniform(2400.0, 6800.0), 2))
        )
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "transfer",
                customer.account_id,
                ip_addr,
                dev_id,
                phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_phone=True,
                is_new_payee=True,
                home_ip_match=False,
                support_bypass_request=True,
                amount_usd=amt,
                split_transfer_count=2 if behavior_shift else 1,
                minutes_since_new_auth=auth_delay + pay_delay,
                minutes_since_payee_add=pay_delay,
            )
        )

    elif family == HELDOUT_FAMILY:
        # Exact held-out spec (docs/heldout-family-spec.md):
        # 3 to 9 denied push prompts in 15 to 45 minutes from one new IP,
        # 1 approval, optional 30% second approval attempt from different IP,
        # 1 new authenticator on new device, 1 new payee in 10 to 120 minutes,
        # 1 large transfer.
        n_denials = int(rng.integers(3, 10))
        window_min = int(rng.integers(15, 46))
        offsets = sorted(int(x) for x in rng.integers(0, max(1, window_min), size=n_denials))
        for idx, off in enumerate(offsets, start=1):
            events.append(
                _base_event(
                    next_eid(),
                    seed,
                    t + off,
                    round_idx,
                    "mfa_prompt",
                    customer.account_id,
                    ip_addr,
                    dev_id,
                    customer.phone_id,
                    "",
                    is_new_ip=True,
                    home_ip_match=False,
                    mfa_denied=True,
                    mfa_denials_45m=idx,
                )
            )
        t += window_min + 1
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "mfa_approve",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                "",
                is_new_ip=True,
                home_ip_match=False,
                mfa_denied=False,
                mfa_denials_45m=n_denials,
                mfa_approval_after_denials=True,
            )
        )
        if float(rng.random()) < 0.30:
            second_ip = _rand_ip(rng, 203)
            events.append(
                _base_event(
                    next_eid(),
                    seed,
                    t + 2,
                    round_idx,
                    "mfa_approve",
                    customer.account_id,
                    second_ip,
                    dev_id,
                    customer.phone_id,
                    "",
                    is_new_ip=True,
                    home_ip_match=False,
                    mfa_denials_45m=n_denials,
                    mfa_approval_after_denials=True,
                    second_approval_diff_ip=True,
                )
            )
        t += int(rng.integers(3, 9))
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "device_enroll",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                home_ip_match=False,
                new_authenticator=True,
                mfa_denials_45m=n_denials,
            )
        )
        auth_delay = int(rng.integers(10, 121))
        t += auth_delay
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "payee_add",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_payee=True,
                home_ip_match=False,
                new_authenticator=True,
                minutes_since_new_auth=auth_delay,
            )
        )
        pay_delay = int(rng.integers(3, 25))
        t += pay_delay
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "transfer",
                customer.account_id,
                ip_addr,
                dev_id,
                customer.phone_id,
                payee_id,
                is_new_ip=True,
                is_new_device=True,
                is_new_payee=True,
                home_ip_match=False,
                new_authenticator=True,
                amount_usd=float(round(rng.uniform(2600.0, 8500.0), 2)),
                minutes_since_new_auth=auth_delay + pay_delay,
                minutes_since_payee_add=pay_delay,
            )
        )
    elif family == QUIET_REUSE_FAMILY:
        # Single low-noise transfer reusing confirmed-bad infrastructure from Round 0
        # without an unfamiliar multi-stage chain (local_score=1, pattern gate off).
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "transfer",
                customer.account_id,
                ip_addr,
                customer.home_device,
                customer.phone_id,
                payee_id,
                is_new_ip=False,
                is_new_device=False,
                is_new_payee=True,
                home_ip_match=False,
                amount_usd=float(round(rng.uniform(850.0, 1550.0), 2)),
            )
        )
    else:
        raise ValueError(f"Unknown attack family: {family}")

    incident_gt = {
        "attack_id": attack_id,
        "round_idx": int(round_idx),
        "slot_idx": int(slot_idx),
        "account_id": customer.account_id,
        "family": family,
        "tactic": tactic,
        "start_min": int(start_min),
        "event_ids": [e["event_id"] for e in events],
        "transfer_event_id": events[-1]["event_id"],
        "entities_used": [
            ["ip", ip_addr],
            ["device", dev_id],
            ["phone", phone_id],
            ["payee", payee_id],
        ],
    }
    return events, incident_gt


def _build_lookalike(
    rng: np.random.Generator,
    seed: int,
    customer: CustomerProfile,
    kind: str,
    round_idx: int,
    start_min: int,
    id_prefix: str,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    step = 0

    def next_eid() -> str:
        nonlocal step
        step += 1
        return f"{id_prefix}_{step:02d}"

    t = int(start_min)
    if kind == "traveler_new_phone":
        travel_ip = _rand_ip(rng, 172)
        travel_dev = f"dev_{_rand_hex(rng, 4)}"
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "login",
                customer.account_id,
                travel_ip,
                travel_dev,
                customer.phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                home_ip_match=False,
                travel_country_change=True,
                failed_logins_15m=int(rng.integers(0, 3)),
            )
        )
        events.append(
            _base_event(
                next_eid(),
                seed,
                t + 6,
                round_idx,
                "device_enroll",
                customer.account_id,
                travel_ip,
                travel_dev,
                customer.phone_id,
                "",
                is_new_ip=True,
                is_new_device=True,
                home_ip_match=False,
                travel_country_change=True,
            )
        )
        # Occasional traveler adds a legitimate hotel/local payee from abroad.
        use_new_payee = float(rng.random()) < 0.35
        target_payee = f"payee_{_rand_hex(rng, 4)}" if use_new_payee else customer.known_payee
        events.append(
            _base_event(
                next_eid(),
                seed,
                t + 18,
                round_idx,
                "transfer",
                customer.account_id,
                travel_ip,
                travel_dev,
                customer.phone_id,
                target_payee,
                is_new_ip=True,
                is_new_device=True,
                is_new_payee=use_new_payee,
                home_ip_match=False,
                travel_country_change=True,
                amount_usd=float(round(rng.uniform(180.0, 2350.0 if use_new_payee else 380.0), 2)),
            )
        )
    elif kind == "real_sim_upgrade":
        new_phone = f"phone_{_rand_hex(rng, 4)}"
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "support_contact",
                customer.account_id,
                customer.home_ip,
                customer.home_device,
                new_phone,
                "",
                is_new_phone=True,
                home_ip_match=True,
                sim_port_flag=False,
            )
        )
        events.append(
            _base_event(
                next_eid(),
                seed,
                t + 30,
                round_idx,
                "login",
                customer.account_id,
                customer.home_ip,
                customer.home_device,
                new_phone,
                "",
                is_new_phone=True,
                home_ip_match=True,
            )
        )
    elif kind == "forgotten_password_night":
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "password_reset",
                customer.account_id,
                customer.home_ip,
                customer.home_device,
                customer.phone_id,
                "",
                is_night_hour=True,
                home_ip_match=True,
                password_reset_recent=True,
                failed_logins_15m=2,
            )
        )
        events.append(
            _base_event(
                next_eid(),
                seed,
                t + 8,
                round_idx,
                "login",
                customer.account_id,
                customer.home_ip,
                customer.home_device,
                customer.phone_id,
                "",
                is_night_hour=True,
                home_ip_match=True,
            )
        )
    elif kind == "shared_family_device":
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "login",
                customer.account_id,
                customer.home_ip,
                customer.family_device,
                customer.phone_id,
                "",
                home_ip_match=True,
                known_family_device=True,
            )
        )
        events.append(
            _base_event(
                next_eid(),
                seed,
                t + 15,
                round_idx,
                "transfer",
                customer.account_id,
                customer.home_ip,
                customer.family_device,
                customer.phone_id,
                customer.known_payee,
                home_ip_match=True,
                known_family_device=True,
                amount_usd=float(round(rng.uniform(90.0, 420.0), 2)),
            )
        )
    elif kind == "payday_spike":
        events.append(
            _base_event(
                next_eid(),
                seed,
                t,
                round_idx,
                "transfer",
                customer.account_id,
                customer.home_ip,
                customer.home_device,
                customer.phone_id,
                customer.known_payee,
                home_ip_match=True,
                payday_window=True,
                amount_usd=float(round(rng.uniform(1400.0, 2900.0), 2)),
            )
        )
    elif kind == "phone_replacement":
        # Held-out look-alike: 1 to 2 denied push prompts from home IP, no new payee within 24h.
        n_denials = int(rng.integers(1, 3))
        new_dev = f"dev_{_rand_hex(rng, 4)}"
        for idx in range(1, n_denials + 1):
            events.append(
                _base_event(
                    next_eid(),
                    seed,
                    t + idx * 3,
                    round_idx,
                    "mfa_prompt",
                    customer.account_id,
                    customer.home_ip,
                    new_dev,
                    customer.phone_id,
                    "",
                    is_new_ip=False,
                    is_new_device=True,
                    home_ip_match=True,
                    mfa_denied=True,
                    mfa_denials_45m=idx,
                )
            )
        events.append(
            _base_event(
                next_eid(),
                seed,
                t + n_denials * 3 + 2,
                round_idx,
                "mfa_approve",
                customer.account_id,
                customer.home_ip,
                new_dev,
                customer.phone_id,
                "",
                is_new_ip=False,
                is_new_device=True,
                home_ip_match=True,
                mfa_denials_45m=n_denials,
                mfa_approval_after_denials=False,
            )
        )
        events.append(
            _base_event(
                next_eid(),
                seed,
                t + n_denials * 3 + 6,
                round_idx,
                "device_enroll",
                customer.account_id,
                customer.home_ip,
                new_dev,
                customer.phone_id,
                "",
                is_new_ip=False,
                is_new_device=True,
                home_ip_match=True,
                new_authenticator=True,
            )
        )
    else:
        raise ValueError(f"Unknown look-alike type: {kind}")

    return events


def generate_background_stream(
    seed: int,
    n_customers: int = 300,
    target_events: int = 2000,
) -> tuple[list[CustomerProfile], AttackerInfra, list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Generate customers, attacker infra, routine benign events, and benign look-alikes."""
    rng = np.random.default_rng(seed)
    customers = _make_customers(rng, n_customers)
    infra = _make_attacker_infra(rng)

    events: list[dict[str, Any]] = []
    event_gt: dict[str, dict[str, Any]] = {}

    # 6 rounds, each spanning 1440 minutes (1 day) => 8640 minutes total.
    lookalike_kinds = list(BENIGN_LOOKALIKES)
    if is_sealed_seed(seed):
        lookalike_kinds.append("phone_replacement")

    # Reserve ~90 events for the 12 attacks (6 rounds x 2 attacks).
    n_lookalikes = 48
    n_routine = max(100, target_events - 90 - n_lookalikes * 2)

    # Routine benign events across customers and 6 rounds
    routine_types = ("login", "transfer", "mfa_prompt", "mfa_approve", "support_contact")
    routine_probs = (0.48, 0.28, 0.10, 0.10, 0.04)
    for i in range(n_routine):
        c = customers[int(rng.integers(0, n_customers))]
        r_idx = int(i * 6 // n_routine)
        t_min = int(r_idx * 1440 + int(rng.integers(0, 1440)))
        etype = str(rng.choice(routine_types, p=routine_probs))
        eid = f"ev_{seed}_{i:05d}"
        amt = (
            float(round(max(15.0, rng.normal(c.avg_transfer_usd, 90.0)), 2))
            if etype == "transfer"
            else 0.0
        )
        payee = c.known_payee if etype == "transfer" else ""
        ev = _base_event(
            eid,
            seed,
            t_min,
            r_idx,
            etype,
            c.account_id,
            c.home_ip,
            c.home_device,
            c.phone_id,
            payee,
            amount_usd=amt,
        )
        events.append(ev)
        event_gt[eid] = {
            "is_attack": False,
            "attack_id": None,
            "family": None,
            "tactic": None,
            "is_lookalike": False,
            "lookalike_type": None,
        }

    # Benign look-alikes distributed across the 6 rounds on dedicated benign accounts
    # (keep indices 0..199 benign-eligible, 200..299 victim pool so benign FAR is clean)
    for j in range(n_lookalikes):
        c = customers[int(rng.integers(0, max(1, min(200, n_customers))))]
        r_idx = j % 6
        kind = lookalike_kinds[j % len(lookalike_kinds)]
        t_min = int(r_idx * 1440 + int(rng.integers(60, 1300)))
        la_events = _build_lookalike(
            rng, seed, c, kind, r_idx, t_min, f"ev_{seed}_{50000 + j * 10:05d}"
        )
        for ev in la_events:
            events.append(ev)
            event_gt[ev["event_id"]] = {
                "is_attack": False,
                "attack_id": None,
                "family": None,
                "tactic": None,
                "is_lookalike": True,
                "lookalike_type": kind,
            }

    return customers, infra, events, event_gt


def default_replay_schedule(seed: int) -> list[tuple[int, int, str, str]]:
    """Fixed 6 rounds x 2 attacks = 12 attacks schedule for paired replay lane.

    Includes identifier_reuse (tests H1), identifier_rotation and behavior_change
    (tests H2), and held-out mfa_fatigue ONLY on sealed seeds 101 to 130.
    """
    rng = np.random.default_rng(seed * 97 + 13)
    schedule: list[tuple[int, int, str, str]] = []
    sealed = is_sealed_seed(seed)

    # Round 0 seeds initial incidents so Analyst confirms patterns before later rounds.
    for r_idx in range(6):
        for slot_idx in range(2):
            if sealed and r_idx >= 1 and slot_idx == 1:
                # Held-out mfa_fatigue appears on sealed seeds 101..130 (5 per world).
                family = HELDOUT_FAMILY
                tactic = "identifier_rotation" if r_idx % 2 == 1 else "behavior_change"
            else:
                fam_idx = (r_idx * 2 + slot_idx + int(rng.integers(0, len(DEV_ATTACK_FAMILIES)))) % len(
                    DEV_ATTACK_FAMILIES
                )
                family = DEV_ATTACK_FAMILIES[fam_idx]
                if r_idx == 0:
                    tactic = "identifier_reuse" if slot_idx == 0 else "identifier_rotation"
                elif slot_idx == 0:
                    tactic = "identifier_reuse" if r_idx in (1, 3) else "identifier_rotation"
                else:
                    tactic = "behavior_change" if r_idx in (2, 4) else "identifier_rotation"
            schedule.append((r_idx, slot_idx, family, tactic))
    return schedule


def generate_world(
    seed: int,
    n_customers: int = 300,
    target_events: int = 2000,
    attack_schedule: list[tuple[int, int, str, str]] | None = None,
) -> GeneratedWorld:
    """Generate a complete deterministic world with separated events and ground truth."""
    customers, infra, events, event_gt = generate_background_stream(
        seed=seed, n_customers=n_customers, target_events=target_events
    )
    schedule = attack_schedule if attack_schedule is not None else default_replay_schedule(seed)
    atk_rng = np.random.default_rng(seed * 1009 + 7)

    # Victim accounts drawn from dedicated pool [200..299] when n_customers >= 220
    victim_start = 200 if n_customers >= 220 else max(0, n_customers - 20)
    victim_indices = list(range(victim_start, n_customers))
    atk_rng.shuffle(victim_indices)

    incidents: list[dict[str, Any]] = []
    for k, (r_idx, slot_idx, family, tactic) in enumerate(schedule):
        victim = customers[victim_indices[k % len(victim_indices)]]
        start_min = int(r_idx * 1440 + (220 if slot_idx == 0 else 760) + int(atk_rng.integers(0, 90)))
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
            id_prefix=f"ev_{seed}_{70000 + k * 20:05d}",
        )
        incidents.append(inc_gt)
        for ev in inc_events:
            events.append(ev)
            event_gt[ev["event_id"]] = {
                "is_attack": True,
                "attack_id": inc_gt["attack_id"],
                "family": family,
                "tactic": tactic,
                "is_lookalike": False,
                "lookalike_type": None,
            }

    # Break same-minute timestamp ties with a seeded shuffle before assigning opaque
    # sequential IDs so neither prefix nor tie-break order reveals event class.
    tie_order = atk_rng.permutation(len(events))
    indexed = list(enumerate(events))
    indexed.sort(key=lambda pair: (pair[1]["timestamp_min"], int(tie_order[pair[0]])))
    events = [ev for _, ev in indexed]
    id_remap: dict[str, str] = {}
    new_event_gt: dict[str, dict[str, Any]] = {}
    for seq_idx, ev in enumerate(events):
        old_id = ev["event_id"]
        opaque_id = f"ev_{seed}_{seq_idx:05d}"
        id_remap[old_id] = opaque_id
        ev["event_id"] = opaque_id
        new_event_gt[opaque_id] = event_gt[old_id]
    for inc in incidents:
        inc["event_ids"] = [id_remap[eid] for eid in inc["event_ids"]]
        inc["transfer_event_id"] = id_remap[inc["transfer_event_id"]]
    event_gt = new_event_gt
    ground_truth = {
        "seed": seed,
        "sealed": is_sealed_seed(seed),
        "n_customers": n_customers,
        "n_events": len(events),
        "n_incidents": len(incidents),
        "incidents": incidents,
        "events_by_id": event_gt,
        "benign_accounts": sorted(
            {c.account_id for c in customers} - {inc["account_id"] for inc in incidents}
        ),
    }
    return GeneratedWorld(
        seed=seed,
        n_customers=n_customers,
        events=events,
        ground_truth=ground_truth,
    )


def quiet_reuse_schedule(seed: int) -> list[tuple[int, int, str, str]]:
    """Pre-registered secondary slice (PREREG Amendment 2, freeze-v3): quiet exact-ID reuse.

    Round 0 establishes confirmed bad infrastructure and multi-stage patterns.
    Rounds 1..5 pair 5 quiet_reuse attacks (slot 0, exact-ID reuse without multi-stage
    behavioral cues) with 5 rotated/behavior-shifted attacks (slot 1).
    """
    rng = np.random.default_rng(seed * 131 + 17)
    schedule: list[tuple[int, int, str, str]] = []
    for r_idx in range(6):
        for slot_idx in range(2):
            if r_idx == 0:
                fam = DEV_ATTACK_FAMILIES[int(rng.integers(0, len(DEV_ATTACK_FAMILIES)))]
                tactic = "identifier_reuse" if slot_idx == 0 else "identifier_rotation"
                schedule.append((r_idx, slot_idx, fam, tactic))
            elif slot_idx == 0:
                schedule.append((r_idx, slot_idx, QUIET_REUSE_FAMILY, "identifier_reuse"))
            else:
                fam = DEV_ATTACK_FAMILIES[int(rng.integers(0, len(DEV_ATTACK_FAMILIES)))]
                tactic = "behavior_change" if r_idx % 2 == 0 else "identifier_rotation"
                schedule.append((r_idx, slot_idx, fam, tactic))
    return schedule


def generate_quiet_reuse_world(
    seed: int,
    n_customers: int = 300,
    target_events: int = 2000,
) -> GeneratedWorld:
    """Generate a deterministic quiet-reuse secondary experiment world."""
    return generate_world(
        seed=seed,
        n_customers=n_customers,
        target_events=target_events,
        attack_schedule=quiet_reuse_schedule(seed),
    )


def serialize_events_canonical(events: list[dict[str, Any]]) -> bytes:
    """Canonical byte serialization for cross-process determinism hashing."""
    lines = [json.dumps(ev, sort_keys=True, separators=(",", ":")) for ev in events]
    return ("\n".join(lines) + "\n").encode("utf-8")


def world_events_sha256(events: list[dict[str, Any]]) -> str:
    return hashlib.sha256(serialize_events_canonical(events)).hexdigest()
