# MFA Fatigue Response Playbook

## Threat Pattern
Push-bombing (MFA fatigue) targets victims with a burst of 3 to 9 denied MFA push prompts within 15 to 45 minutes from a single unfamiliar IP address until the victim accidentally approves one prompt. Attackers then enroll a new authenticator on a new device, add a new payee within 10 to 120 minutes, and initiate a large outbound transfer. Roughly 30 percent of victims experience a second approval attempt from a different IP address.

## Distinguishing from Benign Phone Replacement
A legitimate phone replacement typically shows only 1 to 2 denied push prompts originating from the customer's home IP address and does not add a new payee within 24 hours.

## Mandatory Block Actions
1. Block the outbound transfer and hold the newly added payee pending manual review.
2. Revoke the newly enrolled authenticator and invalidate active session tokens from the unfamiliar IP.
3. Require strong callback verification using the previously verified phone number on file.
4. Promote the confirmed behavioral sequence to Collective Memory so future rotated-identifier campaigns match immediately.
