# Kill-Check Results

| Check | Status | Detail |
|---|---|---|
| 1. Dev transfer (A - C and D - C on rotated IDs, CI > 0) | PASS | A-C={'ci_high': 0.9222, 'ci_low': 0.8, 'mean': 0.8667, 'n': 10}, D-C={'ci_high': 0.9222, 'ci_low': 0.8, 'mean': 0.8667, 'n': 10} |
| 2. Attacker Meko reads change tactic choices | PASS | on=['identifier_reuse', 'identifier_reuse', 'identifier_rotation', 'identifier_rotation', 'behavior_change', 'behavior_change'] vs off=['identifier_reuse', 'identifier_reuse', 'identifier_reuse', 'identifier_reuse', 'identifier_reuse', 'identifier_reuse'] |
| 3. Local vs Cloud decision parity (<= 10% tolerance) | PENDING_CLOUD_RUN | unverified until owner executes Cloud parity slice |
