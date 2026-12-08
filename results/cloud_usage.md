# Meko Cloud Budget Guard (Dry Run Plan)

- Dry run: `True`
- Stop line ratio: `70%`

| Meter | Baseline | This Run | Total | Stop Line (70%) | Free Quota | % Used |
|---|---:|---:|---:|---:|---:|---:|
| `memory_search` | 36 | 180 | 216 | 700 | 1000 | 21.6% |
| `kb_search` | 0 | 0 | 0 | 700 | 1000 | 0.0% |
| `context_search` | 0 | 18 | 18 | 700 | 1000 | 1.8% |
| `memory_add` | 20 | 159 | 179 | 7000 | 10000 | 1.8% |
| `conversation_turn` | 0 | 0 | 0 | 700 | 1000 | 0.0% |
| `datapack_create` | 2 | 3 | 5 | 7 | 10 | 50.0% |
