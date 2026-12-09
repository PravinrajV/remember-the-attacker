# Held-out attack family spec (sealed test only). Written Dec 8, 2026 before any detector code or dev tuning.
Family id: mfa_fatigue
Steps (in order, per victim): 1) 3 to 9 push MFA prompts denied within 15 to 45 minutes from one new IP; 2) one push approved; 3) a new authenticator app enrolled from a new device; 4) a new payee added within 10 to 120 minutes; 5) one large transfer.
Jitter: step gaps drawn uniform in the stated ranges; IP and device always new random ids; 30% of victims see a second approval attempt from a different IP.
Paired benign look-alike: customer replacing a phone enrolls a new authenticator after 1 to 2 denied prompts from the home IP, with no new payee within 24 hours.
Rules: this family and its look-alike never appear on dev seeds 1 to 30. They are generated only for sealed seeds 101 to 130. The generator code path for it is written and hashed now; changes after this point void the held-out claim.
