# Early Pre-Build Spike Summary (ID Retrieval & Write Visibility)

- **Scope:** Early local and Cloud Free probe executed by the owner prior to building the Remember the Attacker evaluation arena. Reported here for traceability of design choices in `README.md` and `METHODOLOGY.md`; not part of the pre-registered sealed arena runs.

| Measurement | Backend | Observed Value |
|---|---|---|
| Standalone exact account-ID recall@5 | Local Meko (`1.20261207.0`) | `0.596` |
| Standalone exact account-ID recall@5 (20 events) | Meko Cloud Free | `0.45` (`9 / 20`) |
| Search-based write visibility polling miss rate (within 2 s) | Local Meko (`1.20261207.0`) | `7% to 15%` |
| Search-based write visibility polling miss rate (4 polls up to 7.8 s) | Meko Cloud Free | `2 / 10` |
| Direct write confirmation via `memory_get_by_id` (first call) | Meko Cloud Free | `19 / 19` (median `661 ms`) |

- **Note on arena impact:** Although these early probe numbers motivated avoiding search-based write polling and adding an exact-key SQL store in Arm D, standalone exact-ID recall barely limited Arm A's recall on the headline `freeze-v2` arena (`A == D = 0.933`) or on the equalized-weight `+3.5` sensitivity run (`0.980 [0.947, 1.000]` quiet-reuse recall, `0.925` overall vs Arm D `0.928`; `results/quiet_reuse_weight_sensitivity.json`).
