# Step-Up and Block Policy

## Decision Tiers
Every identity or money event resolves to one of three actions:
- **ALLOW**: Composite risk score below the frozen step-up threshold. No decision trace turn is logged to conserve trace quota.
- **STEP_UP**: Composite risk score at or above the frozen step-up threshold and below the block threshold. Require out-of-band verification and record a decision trace turn explaining the contributing signals.
- **BLOCK**: Composite risk score at or above the frozen block threshold. Freeze the transfer or sensitive change, search the fraud playbooks for response guidance, and record a decision trace turn with reasoning and remediation plan.

## False-Alarm Guardrail
Thresholds are calibrated on development seeds only so that benign accounts incur no more than 1 benign step-up per 100 benign accounts per world. Once calibrated for evaluation, thresholds are frozen and never adjusted on sealed seeds.

## Explainability Standard
Every STEP_UP and BLOCK decision must cite:
1. Local event risk score and triggering observables.
2. Any exact entity-table matches (shared bad IP, device, phone, payee, or prior account risk signals).
3. Any retrieved Meko signal memories or promoted Collective Memory behavioral patterns.
4. The matched response playbook passage for BLOCK actions.
