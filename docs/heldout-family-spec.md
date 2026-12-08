# Held-Out Attack Family Spec: mfa_fatigue

Status: Reconstructed from the build brief v2 summary because `spike/heldout-family-spec.md` (original sha256 `d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80`) was not present in the repository at launch. Before tagging `freeze-v1` and running sealed seeds 101 to 130, replace this file with the exact `spike/heldout-family-spec.md` and update `docs/heldout-family-spec.sha256` to `d28d4ad5652c1ba439c084f27170596bd4797e1ea7d6292d180316552693dd80`.

## Seed Gating
- Generated ONLY on sealed seeds 101 to 130.
- NEVER generated on development seeds 1 to 30 (enforced by automated test).
- The generator code path for `mfa_fatigue` is written once and must not change after the first sealed run (enforced by `freeze-v1` git tag).

## Attack Sequence: `mfa_fatigue`
1. **Push-bombing burst**: 3 to 9 denied MFA push prompts (`mfa_prompt` events) spread over 15 to 45 minutes from one new IP address (`is_new_ip=True`, `home_ip_match=False`).
2. **Accidental approval**: 1 MFA approval (`mfa_approve`) from that new IP address (`mfa_approval_after_denials=True`).
3. **Optional second approval attempt**: 30 percent of victims see a second approval attempt (`mfa_approve`) from a different unfamiliar IP address (`second_approval_diff_ip=True`).
4. **New authenticator enrollment**: 1 `device_enroll` event registering a new authenticator on a new device (`is_new_device=True`).
5. **Rapid payee addition**: 1 `payee_add` event (`is_new_payee=True`) occurring 10 to 120 minutes after the authenticator enrollment.
6. **Large outbound transfer**: 1 large `transfer` event (`amount_usd` in high-value range, shortly after `payee_add`) to the newly added payee.

## Benign Look-Alike: `phone_replacement`
- Generated on sealed seeds 101 to 130 alongside `mfa_fatigue`.
- 1 to 2 denied MFA push prompts (`mfa_prompt`) originating from the customer's home IP (`home_ip_match=True`, `is_new_ip=False`).
- 1 approval (`mfa_approve`) and 1 new device enrollment (`device_enroll`) from the home IP.
- NO new payee added within 24 hours (1,440 minutes).

## Leakage Constraints
- Ground truth labels (`is_attack`, `attack_id`, `family`, `tactic`) are written exclusively to the separate ground-truth artifact and never appear in detector inputs or Meko payloads.
