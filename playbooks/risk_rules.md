# Risk Rules Playbook

## Purpose
This playbook defines baseline risk scoring signals across the four detection surfaces: Login, Device, Support, and Transaction. Detectors emit short plain-English risk sentences only when local score reaches 2 or higher, and query shared memory only on identity or money events at score 1 or higher.

## Core Risk Indicators
1. Login and authentication velocity:
   - Repeated failed login attempts or burst of denied push prompts from an unfamiliar IP address.
   - Off-hours password resets paired with a new IP or anomalous session token.
2. Device and authenticator changes:
   - New device or authenticator enrollment shortly after SIM port indicators, password reset, or denied push prompts.
   - Rapid shift from known household device to unseen device on an unfamiliar network.
3. Support channel pressure:
   - Caller requests phone number change, SIM re-binding, or MFA verification bypass with urgency language.
4. Money movement velocity:
   - New payee creation followed within 10 to 120 minutes by an unusually large transfer or split transfers just under review thresholds.

## Benign Look-Alikes to Avoid Over-Flagging
- Traveler logging in from a new phone without a new payee or rapid high-value drain.
- Carrier SIM upgrade initiated without urgent support bypass or immediate outbound transfer.
- Forgotten password at night from a known device or home IP.
- Shared family device already linked to the account's normal pattern.
- Payday incoming deposit followed by routine bill or recurring payee transfer.
- Legitimate phone replacement showing 1 to 2 denied push prompts from the home IP with no new payee within 24 hours.
