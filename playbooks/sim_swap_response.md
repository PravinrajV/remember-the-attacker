# SIM Swap Response Playbook

## Threat Pattern
SIM swap account takeovers combine carrier phone-port indicators or support verification changes with a password reset, a new device enrollment, and a rapid new payee addition followed by an outbound transfer.

## Mandatory Block Actions
1. Place an immediate hold on outbound transfers to payees added within the past 24 hours.
2. Disable SMS-based one-time passcodes for the affected account until carrier ownership is re-verified.
3. Cross-check the new device, IP address, and payee against the entity table for linked victim accounts.
4. Escalate the confirmed behavioral pattern to the Analyst for delayed confirmation and Collective Memory promotion.
