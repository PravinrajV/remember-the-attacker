# Explain This Decision: Plain-English Walkthroughs

These walkthroughs are generated directly from recorded Meko decision traces (templated with `ANALYST_LLM=off`, zero paid LLM calls).

## Walkthrough 1: BLOCK on `payee_add` (`ev_atk_1_r1_0_03`)

- **Account**: `acct_7c219336` at minute `1736` (round 1)
- **Triggering detector**: `transaction` (local score 2, composite score 10.10)
- **What happened**: new payee added from unfamiliar IP, payee added 27m after new authentication
- **Entity table lookup (+5.90)**: confirmed bad device=dev_a9151ce1; confirmed bad ip=ip_198_129_154_141; confirmed bad payee=payee_87a42784; shared device=dev_a9151ce1 seen on acct_2033b693; prior account signals from device, login
- **Shared signal memory (+0.00)**: none
- **Confirmed pattern memory (+2.20)**: Confirmed multi-stage behavioral pattern: unfamiliar network authentication anomaly or credential reset, new device or authenticator enrollm
- **Playbook guidance**: Document: mfa_fatigue_response Section: MFA Fatigue Response Playbook > Mandatory Block Actions  1. Block the outbound transfer and hold the newly added payee pending manual review
- **Summary**: Decision: BLOCK on payee_add for acct_7c219336 (composite score 10.10). Local observables (transaction, score 2): new payee added from unfamiliar IP, payee added 27m after new authentication. SQL entity table matches (+5.90): confirmed bad device=dev_a9151ce1; confirmed bad ip=ip_198_129_154_141; confirmed bad payee=payee_87a42784. Confirmed behavioral pattern memory (+2.20): Confirmed multi-stage behavioral pattern: unfamiliar network authentication anomaly or credential reset, new device or authenticator enrollm. Playbook guidance cited: Document: mfa_fatigue_response Section: MFA Fatigue Response Playbook > Mandatory Block Actions  1. Block the outbound transfer and hold the newly added payee pending manual review

## Walkthrough 2: BLOCK on `transfer` (`ev_atk_1_r1_0_04`)

- **Account**: `acct_7c219336` at minute `1746` (round 1)
- **Triggering detector**: `transaction` (local score 2, composite score 10.10)
- **What happened**: outbound transfer to newly added payee from unfamiliar IP, large outbound amount $2775, transfer 10m after payee addition
- **Entity table lookup (+5.90)**: confirmed bad device=dev_a9151ce1; confirmed bad ip=ip_198_129_154_141; confirmed bad payee=payee_87a42784; shared device=dev_a9151ce1 seen on acct_2033b693; prior account signals from device, login
- **Shared signal memory (+0.00)**: none
- **Confirmed pattern memory (+2.20)**: Confirmed multi-stage behavioral pattern: unfamiliar network authentication anomaly or credential reset, new device or authenticator enrollm
- **Playbook guidance**: Document: mfa_fatigue_response Section: MFA Fatigue Response Playbook > Mandatory Block Actions  1. Block the outbound transfer and hold the newly added payee pending manual review
- **Summary**: Decision: BLOCK on transfer for acct_7c219336 (composite score 10.10). Local observables (transaction, score 2): outbound transfer to newly added payee from unfamiliar IP, large outbound amount $2775, transfer 10m after payee addition. SQL entity table matches (+5.90): confirmed bad device=dev_a9151ce1; confirmed bad ip=ip_198_129_154_141; confirmed bad payee=payee_87a42784. Confirmed behavioral pattern memory (+2.20): Confirmed multi-stage behavioral pattern: unfamiliar network authentication anomaly or credential reset, new device or authenticator enrollm. Playbook guidance cited: Document: mfa_fatigue_response Section: MFA Fatigue Response Playbook > Mandatory Block Actions  1. Block the outbound transfer and hold the newly added payee pending manual review

## Walkthrough 3: BLOCK on `payee_add` (`ev_atk_1_r3_0_03`)

- **Account**: `acct_da5baf62` at minute `4590` (round 3)
- **Triggering detector**: `transaction` (local score 2, composite score 10.10)
- **What happened**: new payee added from unfamiliar IP, payee added 24m after new authentication
- **Entity table lookup (+5.90)**: confirmed bad device=dev_a9151ce1; confirmed bad ip=ip_198_129_154_141; shared device=dev_a9151ce1 seen on acct_2033b693; prior account signals from login, support
- **Shared signal memory (+0.00)**: none
- **Confirmed pattern memory (+2.20)**: Confirmed multi-stage behavioral pattern: unfamiliar network authentication anomaly or credential reset, carrier phone change or support ver
- **Playbook guidance**: Document: mfa_fatigue_response Section: MFA Fatigue Response Playbook > Mandatory Block Actions  1. Block the outbound transfer and hold the newly added payee pending manual review
- **Summary**: Decision: BLOCK on payee_add for acct_da5baf62 (composite score 10.10). Local observables (transaction, score 2): new payee added from unfamiliar IP, payee added 24m after new authentication. SQL entity table matches (+5.90): confirmed bad device=dev_a9151ce1; confirmed bad ip=ip_198_129_154_141; shared device=dev_a9151ce1 seen on acct_2033b693. Confirmed behavioral pattern memory (+2.20): Confirmed multi-stage behavioral pattern: unfamiliar network authentication anomaly or credential reset, carrier phone change or support ver. Playbook guidance cited: Document: mfa_fatigue_response Section: MFA Fatigue Response Playbook > Mandatory Block Actions  1. Block the outbound transfer and hold the newly added payee pending manual review
