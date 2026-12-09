# Meko Cloud Budget Guard (Dry Run Plan, lanes=parity)

- Dry run: `True`
- Stop line ratio: `70%`

| Meter | Baseline | This Run | Total | Stop Line (70%) | Free Quota | % Used |
|---|---:|---:|---:|---:|---:|---:|
| `memory_search` | 45 | 58 | 103 | 700 | 1000 | 10.3% |
| `kb_search` | 1 | 13 | 14 | 700 | 1000 | 1.4% |
| `context_search` | 1 | 6 | 7 | 700 | 1000 | 0.7% |
| `memory_add` | 30 | 50 | 80 | 7000 | 10000 | 0.8% |
| `conversation_turn` | 1 | 21 | 22 | 700 | 1000 | 2.2% |
| `datapack_create` | 4 | 2 | 6 | 7 | 10 | 60.0% |

- Unmetered session calls projected/recorded: `conversation_create`=12, `knowledgebase_upload_document`=0
