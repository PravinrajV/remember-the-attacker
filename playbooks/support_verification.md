# Support Social Engineering Verification Playbook

## Threat Pattern
Attackers contact customer support requesting urgent phone updates, email changes, or MFA resets while bypassing standard knowledge checks. Shortly after a successful bypass, the attacker logs in from a new device or IP and adds a new payee to drain funds.

## Mandatory Block Actions
1. Reject MFA or contact-channel resets when the caller cannot pass multi-factor identity verification.
2. Emit a high-priority risk signal sentence noting the bypass attempt so Transaction and Device detectors receive cross-agent warning.
3. Block transfers initiated within 120 minutes of an unverified support credential reset.
4. Record the full decision trace and notify the Analyst for pattern review.
